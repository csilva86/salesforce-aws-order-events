/**
 * The ERP's answer arrives from AWS. Only routing here; the logic lives in OrderCreatedHandler.
 */
trigger OrderCreatedTrigger on Order_Created__e (after insert) {
    OrderCreatedHandler.apply(Trigger.new);
}
