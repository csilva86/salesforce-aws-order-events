# contracts/

The two events are the contract between Salesforce and AWS. Both sides are tested against these
files, so a field cannot change on one side only.

| Schema | Direction | Who publishes | Who consumes |
| --- | --- | --- | --- |
| [`opportunity-won.schema.json`](opportunity-won.schema.json) | Salesforce → AWS | Apex, when an opportunity reaches Closed Won | Lambda `create_order` |
| [`order-created.schema.json`](order-created.schema.json) | AWS → Salesforce | EventBridge API destination | Apex trigger on `Order_Created__e` |

`examples/valid/` must pass and `examples/invalid/` must fail (each file name says why).
`python -m pytest tests/test_contracts.py` checks both.

To change a contract: bump `Schema_Version__c`, update the schema and its examples, then the
Apex and the Lambda, in the same commit.

**To verify in M4:** the exact shape Event Relay gives `Close_Date__c` in the EventBridge payload.
The schema assumes `YYYY-MM-DD`; the first real relayed event confirms or corrects it.
