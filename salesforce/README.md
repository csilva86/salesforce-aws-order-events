# salesforce/

Salesforce DX project for the org side of the integration.

## What is here (M2 · outbound)

| Metadata | What it does |
| --- | --- |
| `Opportunity_Won__e` | Platform event sent to AWS. Fields = [`contracts/opportunity-won.schema.json`](../contracts/opportunity-won.schema.json). Published **after commit**: a save that rolls back never reaches AWS. |
| `Order_Events__chn` + member | Custom channel carrying `Opportunity_Won__e`. Event Relay (M4) listens to this channel. |
| `Opportunity.ERP_Order_Number__c` | Order number sent back by AWS (M4). |
| `Opportunity.ERP_Order_Status__c` | `Pending` → `Created` or `Rejected`. |
| `OpportunityTrigger` + `OpportunityWonPublisher` | When an opportunity is won for the first time: status becomes `Pending` and one event is published. Reopening and winning again does not send a second order. |
| `OpportunityWonPublisherTest` | 8 tests: fields of the event, insert and update, open deals, win twice, the ERP's answer, 200 records in one save, missing account or amount. |
| `ERP_Order_Fields_Read` | Permission set: sales users can **read** the ERP fields; only the integration writes them. |

Won stages are read from setup (`OpportunityStage.IsWon`), so a renamed won stage still works.

## Deploy

From this folder (`salesforce/`), with the org alias you use:

```bash
sf project deploy start --source-dir force-app --test-level RunSpecifiedTests --tests OpportunityWonPublisherTest --target-org <alias>
```

`RunSpecifiedTests` runs this project's tests and requires 75% coverage of what is deployed. It
does not depend on the rest of the org: with `RunLocalTests`, any untested trigger already in the
org (for example, one with 0% coverage) blocks the deploy even when every test passes. When this
project adds a test class, add it to `--tests` (comma-separated).

Then assign **ERP Order Fields (read)** to the users who should see the fields and add the two
fields to the Opportunity page layout.

## Check it works

1. Open an opportunity and move it to **Closed Won**.
2. Reload: **ERP Order Status** shows `Pending`.
3. Move it back to an open stage and win it again: the status stays `Pending` and no second
   event is sent (the Apex tests prove the event count).

Until M4 connects Event Relay, the events are published in Salesforce but nobody consumes them.
