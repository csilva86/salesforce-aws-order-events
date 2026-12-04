@IsTest
private class OrderCreatedHandlerTest {

    @TestSetup
    static void setup() {
        String openStage = [SELECT ApiName FROM OpportunityStage
                            WHERE IsClosed = FALSE AND IsActive = TRUE ORDER BY SortOrder LIMIT 1].ApiName;
        insert new Opportunity(Name = 'Test deal', StageName = openStage,
                               CloseDate = Date.newInstance(2026, 12, 4), Amount = 100);
    }

    private static Opportunity opp() {
        return [SELECT Id, ERP_Order_Status__c, ERP_Order_Number__c, ERP_Order_Message__c
                FROM Opportunity LIMIT 1];
    }

    private static Order_Created__e created(Id oppId, String orderNumber) {
        return new Order_Created__e(Opportunity_Id__c = oppId, Order_Number__c = orderNumber,
                                    Status__c = 'Created', Schema_Version__c = 1);
    }

    private static void deliver(List<Order_Created__e> answers) {
        Test.startTest();
        EventBus.publish(answers);
        Test.stopTest(); // delivers the events to OrderCreatedTrigger
    }

    @IsTest
    static void aCreatedOrderWritesNumberAndStatus() {
        deliver(new List<Order_Created__e>{ created(opp().Id, 'ORD-2026-000123') });

        Opportunity result = opp();
        Assert.areEqual('Created', result.ERP_Order_Status__c);
        Assert.areEqual('ORD-2026-000123', result.ERP_Order_Number__c);
        Assert.isNull(result.ERP_Order_Message__c);
    }

    @IsTest
    static void aRejectionWritesStatusAndReasonWithoutNumber() {
        deliver(new List<Order_Created__e>{ new Order_Created__e(
            Opportunity_Id__c = opp().Id, Status__c = 'Rejected',
            Message__c = 'Amount is missing or not positive', Schema_Version__c = 1) });

        Opportunity result = opp();
        Assert.areEqual('Rejected', result.ERP_Order_Status__c);
        Assert.areEqual('Amount is missing or not positive', result.ERP_Order_Message__c);
        Assert.isNull(result.ERP_Order_Number__c);
    }

    @IsTest
    static void theSameAnswerTwiceIsHarmless() {
        Id oppId = opp().Id;
        deliver(new List<Order_Created__e>{ created(oppId, 'ORD-2026-000123'), created(oppId, 'ORD-2026-000123') });

        Assert.areEqual('ORD-2026-000123', opp().ERP_Order_Number__c);
    }

    @IsTest
    static void answersForUnknownIdsAreSkippedWithoutBlockingTheOthers() {
        deliver(new List<Order_Created__e>{
            created(null, 'ORD-2026-000001'),
            new Order_Created__e(Opportunity_Id__c = 'not-an-id', Status__c = 'Created',
                                 Order_Number__c = 'ORD-2026-000002', Schema_Version__c = 1),
            new Order_Created__e(Opportunity_Id__c = opp().Id, Status__c = 'Maybe', Schema_Version__c = 1),
            created(opp().Id, 'ORD-2026-000003')
        });

        Assert.areEqual('ORD-2026-000003', opp().ERP_Order_Number__c);
    }

    @IsTest
    static void onlyOpportunityIdsAreAccepted() {
        Account acc = new Account(Name = 'Not an opportunity');
        insert acc;
        Assert.isNull(OrderCreatedHandler.toOpportunityId(acc.Id));
        Assert.isNull(OrderCreatedHandler.toOpportunityId('not-an-id'));
        Assert.isNull(OrderCreatedHandler.toOpportunityId(null));
        Assert.areEqual(opp().Id, OrderCreatedHandler.toOpportunityId(opp().Id));
    }
}
