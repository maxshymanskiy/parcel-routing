<script setup>
import IntegrationCards from './.vitepress/theme/IntegrationCards.vue'
</script>

# Parcel Routing documentation

Integrate pickup-point selection into an online shop, submit purchases from
the shop server, and prepare orders for handover in the cabinet.

<IntegrationCards />

## Integrate checkout

1. Embed the delivery widget with your shop ID and the city code.
2. Read the returned delivery ID from the widget message and keep it with the purchase.
3. Submit the order and delivery ID from the shop backend using your partner key.

The [Partner API](partner-api.md) lists the request fields, responses and retry
rules. The [browser demonstration](browser-demo.md) shows the flow in a
sample bookstore.

## Process orders in the cabinet

Use the [cabinet reference](cabinet-api.md) to read the order queue and record
parcel measurements. Use [batches and handover](batches-api.md) to group
prepared orders and record handover.
