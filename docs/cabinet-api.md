# Cabinet access and order preparation

Each staff account can be
active for one shop. The application uses FastAPI Users for cabinet sessions.

## Sign in and sign out

Send form fields `username` and `password` to
`POST /api/v1/cabinet/auth/login`. The username is the existing case-sensitive
staff login. A successful response sets an HTTP-only cookie for the cabinet
routes. Its browser and server-side lifetimes are both 24 hours. The session
cookie normally requires HTTPS.

`POST /api/v1/cabinet/auth/logout` clears the cookie and deletes the server-side
session. A copied cookie from a logged-out or expired session returns `401`.
Disabling a shop or membership blocks access to its queue with `403`.

Open the cabinet with the staff account assigned to your shop.

## Set up a shop integration

Once your request is approved, use the email invitation to set your password.
The link is single-use and expires after seven days. Use the email from your
application to sign in to the cabinet.

Open **Інтеграція** to find the shop ID, approved checkout origin and widget URL.
The active shop owner can create a private API key here. Copy it into the shop
server's secret configuration while it is visible. Replacing a key immediately
revokes the previous credential.

`GET /api/v1/cabinet/integration` reports the widget configuration, plus
`has_key` and `can_manage_key`. The owner can call
`POST /api/v1/cabinet/integration/key` with `{"replace":false}` to create an
initial key or `{"replace":true}` to replace an existing key. The response
contains `key` and is served with `Cache-Control: no-store`. A stale request
returns `409 SHOP_KEY_STATE_CHANGED`. See the [Partner API](partner-api.md)
for the server-side order flow.

## Read the new-order queue

`GET /api/v1/cabinet/orders` uses the session cookie to identify the shop. The
reply returns an `items` array and `next_offset`. Each item has the internal
and external order IDs, the pickup point ID and address, the delivery payer,
the alternative-points flag, and the packing list as `items` with each
product's `name`, `quantity` and `unit_price_kop`. Orders accepted before the
packing list became required have an empty list. Batch snapshots include the
same list for each order. The queue contains accepted purchases for
the authenticated shop. Its ordering is by external order number as text.
Pass `limit` (1–100, default 50) and the returned `next_offset` as `offset`
to page through the results. A null `next_offset` marks the last page.

To verify the full API flow, create a selection and send the same purchase twice
as described in [Partner API](partner-api.md). Sign in as the shop's staff
account and check that its order appears once. Cancel the purchase and check
that it leaves the new-order queue.

## Prepare orders and measure parcels (F07)

In the cabinet, select **Пакувати** on a new order or drag its card to
**Підготовка**. The whole order moves from **Нові** to **Підготовка**, and the
packing dialog lists what to collect. Use **Виміри** to reopen its
measurements. Add one row for each outer box and weigh it with its packaging.
The cabinet accepts kilograms and centimeters. Box fields may remain empty
while the order is being prepared.

All routes below are relative to `/api/v1/cabinet` and use the same session
cookie and shop membership as the new-order queue.

| Request | Result |
| --- | --- |
| `GET /orders?state=preparing` | List orders in preparation, with the same pagination. The default state remains accepted. |
| `POST /orders/{order_id}/preparation` | Move an accepted order into preparation and return its packing snapshot. A retry returns the current snapshot. |
| `GET /orders/{order_id}/parcels` | Read the packing revision and active boxes, ordered by box number. |
| `PUT /orders/{order_id}/parcels` | Replace the active set of boxes and return the saved snapshot. |

For a PUT request, send `packing_revision` from the last snapshot and a `parcels` array in
the desired order. Include `id` for each retained active box and omit it for a
new box. Each item accepts `weight_g`, `length_mm`, `width_mm`, and `height_mm` as
positive integers or null. Weight is in grams and dimensions are in
millimeters. Omitted measurements save as null. The API assigns sequential
box numbers. A changed or removed box keeps its previous measurements in the
database as an inactive row. Use the IDs returned by the latest snapshot for
further edits.

Example body for a newly prepared order with revision 0 and one new box:

```json
{
  "packing_revision": 0,
  "parcels": [{"weight_g": 850, "length_mm": 250, "width_mm": 180, "height_mm": 120}]
}
```

A stale revision returns `409 PACKING_REVISION_CONFLICT`. Reload the snapshot
before retrying. An inactive, foreign, or repeated box ID returns
`422 INVALID_CURRENT_PARCEL`. An order outside the current shop returns 404.
Cancelling an order removes it from the preparation queue and disables packing
operations while preserving its history. A partner purchase replay preserves
current packing data.
