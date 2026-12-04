/**
 * Writes the ERP's answer (Order_Created__e) on the opportunity.
 * Contract: contracts/order-created.schema.json.
 *
 * Created  → ERP Order Status = Created, ERP Order Number = the number, no message.
 * Rejected → ERP Order Status = Rejected, ERP Order Message = the reason, no number.
 *
 * The same answer can arrive twice (AWS delivers at least once): writing the same values again
 * is harmless. Answers for unknown or non-opportunity ids are logged and skipped, so one bad
 * event never blocks the others.
 *
 * Without sharing and in system mode on purpose: platform event triggers run as the Automated
 * Process user, and the ERP's answer must reach the opportunity whoever owns it. Only the three
 * ERP fields are written.
 */
public without sharing class OrderCreatedHandler {

    public static final String CREATED = 'Created';
    public static final String REJECTED = 'Rejected';
    private static final Integer MAX_RETRIES = 4;

    public static void apply(List<Order_Created__e> events) {
        Map<Id, Order_Created__e> answerByOpportunity = new Map<Id, Order_Created__e>();
        for (Order_Created__e answer : events) {
            Id opportunityId = toOpportunityId(answer.Opportunity_Id__c);
            if (opportunityId == null || (answer.Status__c != CREATED && answer.Status__c != REJECTED)) {
                System.debug(LoggingLevel.WARN, 'Order_Created__e skipped: ' + answer);
                continue;
            }
            answerByOpportunity.put(opportunityId, answer); // the last answer in the batch wins
        }
        if (answerByOpportunity.isEmpty()) {
            return;
        }

        List<Opportunity> updates = new List<Opportunity>();
        for (Opportunity opp : [
            SELECT Id FROM Opportunity WHERE Id IN :answerByOpportunity.keySet() WITH SYSTEM_MODE
        ]) {
            Order_Created__e answer = answerByOpportunity.get(opp.Id);
            Boolean created = answer.Status__c == CREATED;
            updates.add(new Opportunity(
                Id = opp.Id,
                ERP_Order_Status__c = answer.Status__c,
                ERP_Order_Number__c = created ? answer.Order_Number__c : null,
                ERP_Order_Message__c = created ? null : answer.Message__c
            ));
        }

        List<String> failures = new List<String>();
        List<Database.SaveResult> results = Database.update(updates, false, AccessLevel.SYSTEM_MODE);
        for (Integer i = 0; i < results.size(); i++) {
            if (!results[i].isSuccess()) {
                failures.add(updates[i].Id + ': ' + results[i].getErrors()[0].getMessage());
            }
        }
        if (!failures.isEmpty()) {
            // Usually a record lock: let the event bus deliver the batch again, a few times.
            if (EventBus.TriggerContext.currentContext().retries < MAX_RETRIES) {
                throw new EventBus.RetryableException(String.join(failures, '; '));
            }
            System.debug(LoggingLevel.ERROR, 'ERP answers not saved: ' + String.join(failures, '; '));
        }
    }

    @TestVisible
    private static Id toOpportunityId(String value) {
        try {
            Id candidate = Id.valueOf(value);
            return candidate.getSObjectType() == Opportunity.SObjectType ? candidate : null;
        } catch (Exception e) {
            return null;
        }
    }
}
