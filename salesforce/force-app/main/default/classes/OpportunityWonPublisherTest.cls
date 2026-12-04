@IsTest
private class OpportunityWonPublisherTest {

    // Looked up once per test: helpers must not spend the test's SOQL limit (the bulk test
    // builds 200 records).
    private static String wonStageName;
    private static String openStageName;
    private static Id accountId;

    private static String wonStage() {
        if (wonStageName == null) {
            wonStageName = [SELECT ApiName FROM OpportunityStage
                            WHERE IsWon = TRUE AND IsActive = TRUE LIMIT 1].ApiName;
        }
        return wonStageName;
    }

    private static String openStage() {
        if (openStageName == null) {
            openStageName = [SELECT ApiName FROM OpportunityStage
                             WHERE IsClosed = FALSE AND IsActive = TRUE ORDER BY SortOrder LIMIT 1].ApiName;
        }
        return openStageName;
    }

    private static Id testAccountId() {
        if (accountId == null) {
            accountId = [SELECT Id FROM Account LIMIT 1].Id;
        }
        return accountId;
    }

    @TestSetup
    static void setup() {
        insert new Account(Name = 'Distribuidora Exemplo Ltda');
    }

    private static Opportunity newOpportunity(String stage, Decimal amount) {
        return new Opportunity(
            Name = 'Test deal',
            AccountId = testAccountId(),
            StageName = stage,
            CloseDate = Date.newInstance(2026, 12, 4),
            Amount = amount
        );
    }

    @IsTest
    static void winningPublishesOneEventWithTheContractFields() {
        Opportunity opp = newOpportunity(openStage(), 15800.50);
        insert opp;

        Test.startTest();
        opp.StageName = wonStage();
        update opp;
        Test.stopTest();

        Assert.areEqual(1, OpportunityWonPublisher.published.size(), 'one event per won opportunity');
        Opportunity_Won__e event = OpportunityWonPublisher.published[0];
        Assert.areEqual(opp.Id, event.Opportunity_Id__c);
        Assert.areEqual(18, event.Opportunity_Id__c.length(), 'the contract expects an 18-character id');
        Assert.areEqual('Distribuidora Exemplo Ltda', event.Account_Name__c);
        Assert.areEqual(15800.50, event.Amount__c);
        Assert.areEqual(Date.newInstance(2026, 12, 4), event.Close_Date__c);
        Assert.areEqual(3, event.Currency__c.length(), 'ISO 4217 code');
        Assert.areEqual(1, event.Schema_Version__c);
        Assert.areEqual('Pending', [SELECT ERP_Order_Status__c FROM Opportunity WHERE Id = :opp.Id].ERP_Order_Status__c);
    }

    @IsTest
    static void insertingAWonOpportunityPublishes() {
        Test.startTest();
        insert newOpportunity(wonStage(), 100);
        Test.stopTest();

        Assert.areEqual(1, OpportunityWonPublisher.published.size());
    }

    @IsTest
    static void anOpenOpportunityPublishesNothing() {
        Opportunity opp = newOpportunity(openStage(), 100);
        Test.startTest();
        insert opp;
        opp.Amount = 200;
        update opp;
        Test.stopTest();

        Assert.areEqual(0, OpportunityWonPublisher.published.size());
        Assert.isNull([SELECT ERP_Order_Status__c FROM Opportunity WHERE Id = :opp.Id].ERP_Order_Status__c);
    }

    @IsTest
    static void winningAgainAfterReopeningDoesNotPublishAgain() {
        Opportunity opp = newOpportunity(openStage(), 100);
        insert opp;

        Test.startTest();
        opp.StageName = wonStage();
        update opp;
        opp.StageName = openStage();
        update opp;
        opp.StageName = wonStage();
        update opp;
        Test.stopTest();

        Assert.areEqual(1, OpportunityWonPublisher.published.size(), 'one order per opportunity, ever');
    }

    @IsTest
    static void theAnswerFromTheErpDoesNotPublishAgain() {
        Opportunity opp = newOpportunity(wonStage(), 100);
        insert opp;

        Test.startTest();
        opp.ERP_Order_Status__c = 'Created';
        opp.ERP_Order_Number__c = 'ORD-2026-000123';
        update opp;
        Test.stopTest();

        Assert.areEqual(1, OpportunityWonPublisher.published.size(), 'only the original win');
    }

    @IsTest
    static void twoHundredWinsInOneSavePublishTwoHundredEvents() {
        List<Opportunity> opps = new List<Opportunity>();
        for (Integer i = 0; i < 200; i++) {
            opps.add(newOpportunity(openStage(), i + 1));
        }
        insert opps;
        for (Opportunity opp : opps) {
            opp.StageName = wonStage();
        }

        Test.startTest();
        update opps;
        Test.stopTest();

        Assert.areEqual(200, OpportunityWonPublisher.published.size());
    }

    @IsTest
    static void anOpportunityWithoutAccountOrAmountIsStillSent() {
        // AWS validates the contract and answers Rejected with the reason: nothing is lost silently.
        Opportunity opp = newOpportunity(wonStage(), null);
        opp.AccountId = null;

        Test.startTest();
        insert opp;
        Test.stopTest();

        Assert.areEqual(1, OpportunityWonPublisher.published.size());
        Assert.isNull(OpportunityWonPublisher.published[0].Account_Name__c);
        Assert.isNull(OpportunityWonPublisher.published[0].Amount__c);
    }

    @IsTest
    static void wonStagesComeFromSetup() {
        Assert.isTrue(OpportunityWonPublisher.isWonStage(wonStage()));
        Assert.isFalse(OpportunityWonPublisher.isWonStage(openStage()));
        Assert.isFalse(OpportunityWonPublisher.isWonStage(null));
    }
}
