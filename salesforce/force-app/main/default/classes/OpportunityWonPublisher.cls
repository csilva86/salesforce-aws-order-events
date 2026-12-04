/**
 * Publishes Opportunity_Won__e once per opportunity, when it is won.
 * Contract: contracts/opportunity-won.schema.json (Schema_Version__c = 1).
 *
 * Before save, an opportunity that reaches a won stage and was never sent to the ERP gets
 * ERP_Order_Status__c = 'Pending'. After save, every opportunity that became Pending in this save
 * publishes exactly one event. Reopening and winning again does not publish again, because the
 * status is no longer blank (guardrail 4: no duplicate orders, also on the Salesforce side).
 *
 * The event is published after commit (Opportunity_Won__e.publishBehavior), so a save that rolls
 * back never reaches AWS. The event is not validated here: AWS validates it against the contract
 * and answers Rejected, with the reason, when something is missing (for example, no amount).
 */
public with sharing class OpportunityWonPublisher {

    public static final Integer SCHEMA_VERSION = 1;
    public static final String PENDING = 'Pending';

    @TestVisible
    private static List<Opportunity_Won__e> published = new List<Opportunity_Won__e>();

    private static Set<String> wonStages;

    /** Before insert / before update: mark opportunities that are won for the first time. */
    public static void markPending(List<Opportunity> records) {
        for (Opportunity opp : records) {
            if (isWonStage(opp.StageName) && String.isBlank(opp.ERP_Order_Status__c)) {
                opp.ERP_Order_Status__c = PENDING;
            }
        }
    }

    /** After insert / after update: publish one event per opportunity that became Pending now. */
    public static void publish(List<Opportunity> records, Map<Id, Opportunity> oldById) {
        List<Opportunity> toSend = new List<Opportunity>();
        Set<Id> accountIds = new Set<Id>();
        for (Opportunity opp : records) {
            Opportunity old = oldById == null ? null : oldById.get(opp.Id);
            Boolean becamePending = opp.ERP_Order_Status__c == PENDING
                && (old == null || String.isBlank(old.ERP_Order_Status__c));
            if (becamePending) {
                toSend.add(opp);
                if (opp.AccountId != null) {
                    accountIds.add(opp.AccountId);
                }
            }
        }
        if (toSend.isEmpty()) {
            return;
        }

        Map<Id, String> accountNames = accountNames(accountIds);
        List<Opportunity_Won__e> events = new List<Opportunity_Won__e>();
        for (Opportunity opp : toSend) {
            events.add(new Opportunity_Won__e(
                Opportunity_Id__c = opp.Id,
                Account_Name__c = accountNames.get(opp.AccountId),
                Amount__c = opp.Amount,
                Currency__c = currencyOf(opp),
                Close_Date__c = opp.CloseDate,
                Schema_Version__c = SCHEMA_VERSION
            ));
        }

        List<Database.SaveResult> results = EventBus.publish(events);
        for (Integer i = 0; i < results.size(); i++) {
            if (!results[i].isSuccess()) {
                // Never lose an order silently: the save fails and the user sees why.
                toSend[i].addError('Could not send the order to the ERP: '
                    + results[i].getErrors()[0].getMessage());
            }
        }
        published.addAll(events);
    }

    /**
     * System mode on purpose: the ERP needs the customer's name even when the profile of the user
     * who closes the deal hides the Account Name field. The name goes only into the event.
     */
    private static Map<Id, String> accountNames(Set<Id> accountIds) {
        Map<Id, String> names = new Map<Id, String>();
        if (accountIds.isEmpty()) {
            return names;
        }
        for (Account acc : [SELECT Id, Name FROM Account WHERE Id IN :accountIds WITH SYSTEM_MODE]) {
            names.put(acc.Id, acc.Name);
        }
        return names;
    }

    private static String currencyOf(Opportunity opp) {
        if (UserInfo.isMultiCurrencyOrganization()) {
            return (String) opp.get('CurrencyIsoCode');
        }
        return UserInfo.getDefaultCurrency();
    }

    /** Won stages come from setup, so a renamed or extra won stage still counts. */
    @TestVisible
    private static Boolean isWonStage(String stage) {
        if (wonStages == null) {
            wonStages = new Set<String>();
            for (OpportunityStage s : [
                SELECT ApiName, MasterLabel FROM OpportunityStage
                WHERE IsWon = TRUE AND IsActive = TRUE WITH SYSTEM_MODE
            ]) {
                wonStages.add(s.ApiName);
                wonStages.add(s.MasterLabel);
            }
        }
        return stage != null && wonStages.contains(stage);
    }
}
