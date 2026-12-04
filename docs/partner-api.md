# Partner API contract 1.0

The pickup-point list and delivery draft creation are available for the widget
(F04). The Python payload schemas also cover order submission and cancellation
(F06, F29, F34). The order operations below are planned.

## List pickup points

Use `GET /api/v1/pickup-points?city_katottg=UA56060470010041018` to list active
pickup points in Rivne. The list is public and takes these query parameters.

| Parameter | Meaning |
| --- | --- |
| `city_katottg` | Required KATOTTG code in the form `UA` followed by 17 digits. |
| `carrier_code` | Optional exact catalog code, such as `novaposhta`, `meest`, or `ukrposhta` for the Rivne snapshot. |
| `point_type` | Optional filter, either `branch` or `locker`. |
| `q` | Optional case-insensitive substring of the point number or address, up to 100 characters. |
| `limit` | Page size from 1 to 100, with a default of 50. |
| `offset` | Number of matching items to skip, with a default of 0. |

The response has `items` and `next_offset`. Items are sorted by carrier code,
point number as text, and ID. Each item includes its catalog UUID as `id`,
`carrier_code`, `point_type`, `number`, `address`, `latitude`, and `longitude`.
The number, address, and coordinates can be null. An active point with missing
coordinates remains selectable from the list.

For additional pages, send `next_offset` as `offset` with the same filters. A
null `next_offset` marks the last page. A city or filter without matches returns
`{"items":[],"next_offset":null}`. The widget uses the catalog UUID to identify
the chosen point. The delivery draft continues to use a separate `delivery_id`.

## Delivery selection in the browser

Embed the delivery widget with the shop's public UUID. When the buyer selects
an active point from the catalog, the widget calls
`POST /api/v1/delivery-selections` with the shop and point UUIDs:

```json
{"shop_id":"b613fdb3-60ae-45a6-80ec-c4ef60fd9037","pickup_point_id":"92f64995-c2dd-45fa-b928-d36e5f62b9c8"}
```

The API returns `201 Created` with an opaque `delivery_id` and an `expires_at`
timestamp 30 minutes after creation. The UUID identifies a draft for this shop
and point. A disabled or unknown shop, or an inactive or unknown point, returns
`404 Not Found` with `detail: "DELIVERY_SELECTION_UNAVAILABLE"`. No order or
contact fields are accepted by this endpoint.

The widget is planned to send this message via `postMessage` to the shop's
registered origin:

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
