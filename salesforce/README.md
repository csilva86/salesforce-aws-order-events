# salesforce/

Salesforce DX project for the org side of the integration.

## M2 · outbound

| Metadata | What it does |
| --- | --- |
| `Opportunity_Won__e` | Platform event sent to AWS. Fields = [`contracts/opportunity-won.schema.json`](../contracts/opportunity-won.schema.json). Published **after commit**: a save that rolls back never reaches AWS. |
| `Order_Events__chn` + member | Custom channel carrying `Opportunity_Won__e`. Event Relay (M4) listens to this channel. |
| `Opportunity.ERP_Order_Number__c` | Order number sent back by AWS (M4). |
| `Opportunity.ERP_Order_Status__c` | `Pending` → `Created` or `Rejected`. |
| `OpportunityTrigger` + `OpportunityWonPublisher` | When an opportunity is won for the first time: status becomes `Pending` and one event is published. Reopening and winning again does not send a second order. |
| `OpportunityWonPublisherTest` | 8 tests: fields of the event, insert and update, open deals, win twice, the ERP's answer, 200 records in one save, missing account or amount. |
| `ERP_Order_Fields_Read` | Permission set: sales users can **read** the ERP fields; only the integration writes them. |

## M4 · the way back

| Metadata | What it does |
| --- | --- |
| `Order_Created__e` | The ERP's answer, published by AWS. Fields = [`contracts/order-created.schema.json`](../contracts/order-created.schema.json). |
| `Opportunity.ERP_Order_Message__c` | Why the ERP rejected the order. |
| `OrderCreatedTrigger` + `OrderCreatedHandler` | Writes number, status and message on the opportunity. A repeated answer is harmless; unknown ids are skipped without blocking the batch; a locked record is retried. |
| `OrderCreatedHandlerTest` | 5 tests: created, rejected, repeated answer, bad ids mixed with a good one, id type check. |
| `Order_Events_Integration` | Permission set for the integration user: create and read `Order_Created__e`, nothing else. |

The Named Credential, the Event Relay, the integration user and the External Client App are
created in Setup (they hold the AWS account id and the OAuth consumer key): see
[`docs/setup.md`](../docs/setup.md#m4--relay-and-return).

Won stages are read from setup (`OpportunityStage.IsWon`), so a renamed won stage still works.

## Deploy

From this folder (`salesforce/`), with the org alias you use:

```bash
sf project deploy start --source-dir force-app --test-level RunSpecifiedTests --tests OpportunityWonPublisherTest --tests OrderCreatedHandlerTest --target-org <alias>
```

`RunSpecifiedTests` runs this project's tests and requires 75% coverage of what is deployed. It
does not depend on the rest of the org: with `RunLocalTests`, any untested trigger already in the
org (for example, one with 0% coverage) blocks the deploy even when every test passes. When this
project adds a test class, add it to `--tests` (repeat `--tests` for each class).

Then assign **ERP Order Fields (read)** to the users who should see the fields and add the two
fields to the Opportunity page layout.

## Check it works

1. Open an opportunity and move it to **Closed Won**.
2. Reload: **ERP Order Status** shows `Pending`.
3. Move it back to an open stage and win it again: the status stays `Pending` and no second
   event is sent (the Apex tests prove the event count).

Until M4 connects Event Relay, the events are published in Salesforce but nobody consumes them.
