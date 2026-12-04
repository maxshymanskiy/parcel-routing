# Cabinet access and new orders

A preapproved shop has one active staff membership. Each staff account can be
active for one shop. The application uses FastAPI Users for cabinet sessions.

## Sign in and sign out

Send form fields `username` and `password` to
`POST /api/v1/cabinet/auth/login`. The username is the existing case-sensitive
staff login. A successful response sets an HTTP-only cookie for the cabinet
routes. Its browser and database lifetimes are both 24 hours. HTTPS is required
for the cookie by default. For local HTTP at `127.0.0.1`, set
`APP_CONFIG__CABINET_COOKIE_SECURE=false` before starting the application.

`POST /api/v1/cabinet/auth/logout` clears the cookie and deletes the server-side
session. A copied cookie from a logged-out or expired session returns `401`.
Disabling a shop or membership blocks access to its queue with `403`.

To prepare a demo account, use an enabled shop and insert its approved staff
account into `staff_account`, then create an active `shop_member` row with
the `manager` or `owner` role. Generate the password hash with the library:

```bash
uv run --locked python -c 'from getpass import getpass; from fastapi_users.password import PasswordHelper; print(PasswordHelper().hash(getpass()))'
```

## Read the new-order queue

`GET /api/v1/cabinet/orders` uses the session cookie to identify the shop. The
reply returns an `items` array and `next_offset`. Each item has the internal
and external order IDs, the pickup point ID and address, the delivery payer,
and the alternative-points flag. The queue contains accepted purchases for
the authenticated shop. Its ordering is by external order number as text.
Pass `limit` (1–100, default 50) and the returned `next_offset` as `offset`
to page through the results. A null `next_offset` marks the last page.

To verify the full API flow, create a selection and send the same purchase twice
as described in [Partner API](partner-api.md). Sign in as the shop's staff
account and check that its order appears once. Cancel the purchase and check
that it leaves the new-order queue.
