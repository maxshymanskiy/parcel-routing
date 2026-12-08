# Working batches and handover

Sign in to the cabinet before using these routes. The session limits access to
the current shop. The route prefix is /api/v1/cabinet.

## Manage working batches

- GET /batches lists open batches with the strategy, revision, order count,
  locked route count, active box count, and handed-over box count.
- POST /batches creates a batch from a nonempty order_ids array. The optional
  strategy defaults to MIN_COST. FASTEST is the other available strategy.
- GET /batches/{batch_id} reads the current whole orders and their active boxes.
- POST /batches/{batch_id}/orders accepts order_ids and the expected revision.
- PATCH /batches/{batch_id} accepts strategy and the expected revision.
- DELETE /batches/{batch_id}/orders/{order_id}?revision=… returns the whole
  order to preparation. The same action is available through
  POST /orders/{order_id}/preparation with batch_id and batch_revision.

Example body for `POST /batches` with one prepared order. Replace the synthetic
UUID with an order ID from the preparation queue.

```json
{
  "order_ids": ["44444444-4444-4444-8444-444444444444"],
  "strategy": "MIN_COST"
}
```

Only an order in preparation with at least one active box and a weight on each
box can join a batch. A batch mutation returns the current orders, boxes,
strategy, and revision. A stale revision returns BATCH_REVISION_CONFLICT
with 409. Shop isolation covers both orders and batches.

An order belongs to at most one batch. It can be repacked after returning to
preparation. Cancellation removes its membership and increases the batch
revision once while leaving the order and its measurements in history.

## Record handover

POST /orders/{order_id}/handover accepts a nonempty parcel_ids array. Only
active boxes of a current order in a batch can be marked as handed over. This
action records the time and staff account and increments the batch revision
when at least one box is newly marked. It returns the handed-over count, the
total count, the completion flag, and the current batch revision.

A repeated call preserves the existing timestamps, even when it includes new
boxes. The batch detail includes handed_over_at per box. GET /orders with
state=batched lists batch orders with boxes still to hand over. With state=sent
it lists fully handed-over orders. Both views include the counts.

## Compare pickup points and tariffs

`POST /batches/{batch_id}/calculate` accepts the current `revision`. The
`initial_tariffs_kop` field gives the sum of comparable parcel tariffs at
each order's original point. A `null` value means a complete original tariff
is unavailable. The batch summary uses `plan.baseline` to compare total store
costs, including shared carrier handover fees.

`initial_totals` prices the same working parcels as if every order went to the
point its buyer chose, without decisions or locked routes. The cabinet shows
the whole delivery price (shop and buyers) and the saving against these totals.
When `complete` is false in either totals, the saving is unknown. A frequent
cause is a service at the buyer's point that prices by size while the boxes
have only a weight.

With `order_id`, the calculation returns `map_points` for the original point
and points in the reviewed options, including coordinates when available.
Selecting a marker previews the option. The manager can copy a proposal and
record the buyer's agreement through the existing decision route. Only an
explicit decision can change the options available to the working plan.

## Suggest better points for the whole batch

`POST /batches/{batch_id}/suggestions` accepts the current `revision` and runs
the single-order trial for every order that allows alternatives, up to 50
orders. Nothing changes in the plan. Each item carries the trial `token`, the
`choice` to approve, the current and proposed options, and the buyer and store
savings. `reason` is `SAVING`, or `INITIAL_UNAVAILABLE` when the buyer's point
cannot take the parcels and the item proposes a replacement. Items needing a
replacement come first, then the largest savings.

`skipped` lists orders that were not tried: `LOCKED` for a locked route,
`NOT_ALLOWED` without the buyer's permission, `DECIDED` when an approval is
already recorded, and `DECLINED` when the buyer's latest answer was a refusal.

After the call, the manager records the buyer's answer with the item's token
through `POST /batches/{batch_id}/orders/{order_id}/decisions`. An approval
increments the revision, so the cabinet requests fresh suggestions afterwards.
