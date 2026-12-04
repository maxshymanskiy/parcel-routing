# Working batches and handover

Sign in to the cabinet before using these routes. The session limits access to
the current shop. The route prefix is /api/v1/cabinet.

## F10 and F07

- GET /batches lists open batches with the strategy, revision, and order count.
- POST /batches creates a batch from a nonempty order_ids array. The optional
  strategy defaults to MIN_COST. FASTEST is the other available strategy.
- GET /batches/{batch_id} reads the current whole orders and their active boxes.
- POST /batches/{batch_id}/orders accepts order_ids and the expected revision.
- PATCH /batches/{batch_id} accepts strategy and the expected revision.
- DELETE /batches/{batch_id}/orders/{order_id}?revision=… returns the whole
  order to preparation. The same action is available through
  POST /orders/{order_id}/preparation with batch_id and batch_revision.

Only an order in preparation with at least one active box and a weight on each
box can join a batch. A batch mutation returns the current orders, boxes,
strategy, and revision. A stale revision returns BATCH_REVISION_CONFLICT
with 409. Shop isolation covers both orders and batches.

An order belongs to at most one batch. It can be repacked after returning to
preparation. Cancellation removes its membership and increases the batch
revision once while leaving the order and its measurements in history.

## F40

POST /orders/{order_id}/handover accepts a nonempty parcel_ids array. Only
active boxes of a current order in a batch can be marked as handed over. This
action records the time and staff account and increments the batch revision
when at least one box is newly marked. It returns the handed-over count, the
total count, the completion flag, and the current batch revision.

A repeated call preserves the existing timestamps, even when it includes new
boxes. The batch detail includes handed_over_at per box. GET /orders with
state=batched lists batch orders with boxes still to hand over. With state=sent
it lists fully handed-over orders. Both views include the counts.

Migration c9d2238c7d71 creates the batch table and adds nullable membership
and handover fields. Downgrading removes membership and handover history.
