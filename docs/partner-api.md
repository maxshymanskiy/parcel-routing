# Partner API contract 1.0

The Python payload schemas cover delivery selection, order submission, and
cancellation (F04, F06, F29, F34). The HTTP endpoints and runtime behavior below
are planned.

## Delivery selection in the browser

Embed the delivery widget with the shop's public identifier. When the buyer
selects a pickup point, the widget creates a delivery draft and sends this
message via `postMessage` to the shop's registered origin:

```json
{"type":"delivery.selected","delivery_id":"demo-selection-17"}
```

The checkout page checks that the sender origin is the expected widget origin,
the source is its own widget iframe, and the message type is `delivery.selected`.
The shop's checkout form records whether the buyer allows delivery alternatives.
That option starts disabled. Abandoned delivery drafts expire.

## Submit an order

After checkout, the shop server sends `POST /api/v1/orders` with JSON and the
header `Authorization: Bearer <shop-key>`. The key stays on the shop server and
identifies the shop to the API.

```json
{
  "external_order_id": "DEMO-1042",
  "delivery_payer": "STORE",
  "delivery_id": "demo-selection-17",
  "contact": {"name": "Олена", "phone": "+380000000000"},
  "allow_alternatives": true
}
```

`delivery_payer` is either `STORE` or `CUSTOMER`. Omitting
`allow_alternatives` defaults it to `false`. The contact contains one name and
phone number. The schemas trim surrounding whitespace from IDs and contact
strings and reject values that are then empty. Formatting inside the phone
number is preserved. Treat service-issued `delivery_id` and `order_id` values
as opaque strings.

| Scenario | Planned result |
| --- | --- |
| First submission with an available draft | `201 Created` with the new `order_id` and `ACCEPTED`. |
| Retry with the same validated payload for the same shop | `200 OK` with the same `order_id` and its current status, `ACCEPTED` or `CANCELLED`. Measurements and other manager edits are preserved. |
| Submission reuses the same shop's external number with different original purchase data | `409 Conflict`. The existing order keeps its data. |
| A new order uses an expired draft, another shop's draft, or a draft another purchase has used | `422 Unprocessable Content` with error code `DELIVERY_SELECTION_UNAVAILABLE` for each case. |

The idempotency key combines the authenticated shop and the validated
`external_order_id`. Submissions that differ only in surrounding whitespace in
IDs or contact strings match the same original payload. Another shop can use
the same external number with its own draft. An accepted order appears in the
manager dashboard's new-order queue and can receive parcel measurements later.

```json
{"order_id":"demo-order-42","status":"ACCEPTED"}
```

## Cancel an order

The shop server sends `POST /api/v1/orders/cancellations` with the same Bearer
authentication and the original external order number.

```json
{"external_order_id":"DEMO-1042"}
```

Cancellation returns `200 OK` with the service's order ID and status
`CANCELLED`. A repeated cancellation returns the same order ID and status.
A cancellation that arrives first reserves a cancelled record for that shop and
external number. A later submission returns `200 OK` with the same cancelled
receipt. Cancellation removes the order from the working queue and any open
batch. The service recalculates the remaining batch and preserves prior plan
versions in history.

```json
{"order_id":"demo-order-42","status":"CANCELLED"}
```
