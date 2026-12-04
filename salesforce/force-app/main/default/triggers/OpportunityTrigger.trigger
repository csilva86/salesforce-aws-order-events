/**
 * Opportunity trigger. Only routing here; the logic lives in OpportunityWonPublisher.
 */
trigger OpportunityTrigger on Opportunity (before insert, before update, after insert, after update) {
    if (Trigger.isBefore) {
        OpportunityWonPublisher.markPending(Trigger.new);
    } else {
        OpportunityWonPublisher.publish(Trigger.new, Trigger.oldMap);
    }
}
