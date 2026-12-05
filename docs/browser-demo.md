# Browser checkout demonstration

The demo bookstore runs separately from Parcel Routing. It embeds the same
delivery widget that shops use and sends simulated purchases through the
[Partner API](partner-api.md).

## Try the widget

Open the widget demo from the Parcel Routing landing page and select a
pickup point. The demo confirms that the bookstore received the delivery ID
from the iframe. This action creates a delivery draft.

## Try checkout

1. Select **До каталогу** in the widget demo, add a book, and open checkout.
2. Enter synthetic contact details such as `Demo Customer` and `+380000000000`.
3. Select a pickup point and confirm the purchase. The bookstore displays the
   receipt after its server forwards the delivery ID with the order.
4. With access to the demo shop's cabinet, sign in and compare the displayed
   order number and pickup address with the entry in **Нові**.
5. Cancel the purchase from the bookstore and refresh the cabinet queue. The
   order leaves **Нові**.

The buyer can allow delivery alternatives in checkout. The bookstore starts
with that option disabled. The delivery payer is assigned by the demo server.

For an integration of your own, see [delivery selection in the browser](partner-api.md#delivery-selection-in-the-browser)
and [order submission](partner-api.md#submit-an-order).
