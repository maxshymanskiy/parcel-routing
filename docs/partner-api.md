# Partner API

The API supports pickup-point selection and draft creation (F04), authenticated
order submission and cancellation (F06, F34), and shop-scoped purchase events
(F32). F29 also covers embedding the widget and connecting the shop's backend.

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
{"shop_id":"11111111-1111-4111-8111-111111111111","pickup_point_id":"22222222-2222-4222-8222-222222222222"}
```

The API returns `201 Created` with an opaque `delivery_id` and an `expires_at`
timestamp 30 minutes after creation. The UUID identifies a draft for this shop
and point. A disabled or unknown shop, or an inactive or unknown point, returns
`404 Not Found` with `detail: "DELIVERY_SELECTION_UNAVAILABLE"`. No order or
contact fields are accepted by this endpoint.

Embed the widget URL from **Інтеграція** in the cabinet. This example uses
synthetic values. Replace the hostname and shop UUID with the provided values
and use the city code for the checkout.

::: code-group

```html [Checkout HTML]
<iframe
  id="delivery-widget"
  title="Choose a pickup point"
  src="https://routing.example.com/widget?shop_id=11111111-1111-4111-8111-111111111111&amp;city_katottg=UA56060470010041018">
</iframe>
<input type="hidden" name="delivery_id" id="delivery-id">
```

```js:line-numbers {6-11} [Checkout JavaScript]
const widget = document.querySelector('#delivery-widget');
const deliveryId = document.querySelector('#delivery-id');
const widgetOrigin = new URL(widget.src).origin;

window.addEventListener('message', (event) => {
  if (event.origin !== widgetOrigin || event.source !== widget.contentWindow) return;
  if (event.data?.type === 'delivery.resize') {
    widget.style.height = Math.min(Math.max(event.data.height, 260), 900) + 'px';
    return;
  }
  if (event.data?.type !== 'delivery.selected') return;
  if (typeof event.data.delivery_id !== 'string') return;
  deliveryId.value = event.data.delivery_id;
});
```

:::

::: tip Widget appearance
The standalone widget uses a light theme by default. Its iframe URL also accepts
`theme=dark`, `accent=44403c` (a six-digit hex color without `#`), `radius=8`
(0–24 pixels), and `font=system` or `font=serif`. These options apply to the
iframe document independently of the shop page.
:::

The widget requires an enabled shop and the exact allowed checkout origin,
including its port when present. It sends this message via `postMessage`
to that origin:

```json
{"type":"delivery.selected","delivery_id":"33333333-3333-4333-8333-333333333333"}
```

Whenever its content height changes, the widget also sends a
`delivery.resize` message with the height in CSS pixels. Set the iframe height
from it so that the buyer scrolls only the checkout page, which matters most
on phones:

```json
{"type":"delivery.resize","height":512}
```

The checkout page checks that the sender origin is the expected widget origin,
the source is its own widget iframe, and the message type is `delivery.selected`.
The shop's checkout form records whether the buyer allows delivery alternatives.
That option starts disabled. Abandoned delivery drafts expire.

## Submit an order

After checkout, the shop server sends `POST /api/v1/orders` with JSON and the
header `Authorization: Bearer <shop-key>`. The key stays on the shop server and
identifies the shop to the API.

Create the key in the [shop cabinet](cabinet-api.md#set-up-a-shop-integration). Missing, unrecognized or disabled shop
credentials return `401 Unauthorized` with `WWW-Authenticate: Bearer`.
The integration can return `503 Service Unavailable` when order protection is
unavailable. Treat a `503` as a temporary failure and retry the same payload.

```json
{
  "external_order_id": "DEMO-1042",
  "delivery_payer": "STORE",
  "delivery_id": "33333333-3333-4333-8333-333333333333",
  "contact": {"name": "Demo Customer", "phone": "+380000000000"},
  "items": [
    {"name": "Кобзар — Тарас Шевченко", "quantity": 2, "unit_price_kop": 36000},
    {"name": "Місто — Валер’ян Підмогильний", "quantity": 1, "unit_price_kop": 32000}
  ],
  "allow_alternatives": true
}
```

`delivery_payer` is either `STORE` or `CUSTOMER`. Omitting
`allow_alternatives` defaults it to `false`. The contact contains one name and
phone number. The schemas trim surrounding whitespace from IDs and contact
strings and reject values that are then empty. Formatting inside the phone
number is preserved. Treat service-issued `delivery_id` and `order_id` values
as opaque strings. The external order number has a limit of 255 characters.

`items` is the packing list the manager uses to assemble the parcel. Send
1–100 lines in the order they should appear. Each line has a product `name`
(1–255 characters after trimming), an integer `quantity` from 1 to 10 000, and
a `unit_price_kop` of zero or more in kopiykas. Build the lines from the shop's
own catalog on the server, not from values sent by the browser. The service
stores the list as submitted; stock, discounts and payment remain the shop's
records. A submission without `items` returns `422 Unprocessable Content`.

| Scenario | Result |
| --- | --- |
| First submission with an available draft | `201 Created` with the new `order_id` and `ACCEPTED`. |
| Retry with the same validated payload for the same shop | `200 OK` with the same `order_id` and its current status, `ACCEPTED` or `CANCELLED`. Measurements and other manager edits are preserved. |
| Submission reuses the same shop's external number with different original purchase data | `409 Conflict`. The existing order keeps its data. |
| A new order uses an expired draft, another shop's draft, or a draft another purchase has used | `422 Unprocessable Content` with error code `DELIVERY_SELECTION_UNAVAILABLE` for each case. |

The idempotency key combines the authenticated shop and the validated
`external_order_id`. Submissions that differ only in surrounding whitespace in
IDs, contact strings or item names match the same original payload. A retry
with different items is a conflict. Another shop can use
the same external number with its own draft. An accepted order appears in the
cabinet's new-order queue.

```json
{"order_id":"44444444-4444-4444-8444-444444444444","status":"ACCEPTED"}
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
receipt. A live draft from the same shop is consumed and its pickup point is
retained on that cancelled record. Contact details from the late submission
are discarded. The cabinet excludes cancelled orders from open work and\npreserves prior plan versions.

```json
{"order_id":"44444444-4444-4444-8444-444444444444","status":"CANCELLED"}
```
