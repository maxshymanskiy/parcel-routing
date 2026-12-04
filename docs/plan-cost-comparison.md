# Compare the cost of a trial reassignment

`parcel_routing.modules.planning.costs.compare_order_reassignment` evaluates two sets
of assignments for one order against the same fixed assignments for the rest of
the batch. It implements the cost comparison used in F12, F20 and F22. Its caller
supplies quotes for the already selected assignments after checking permission,
pickup-point suitability, and tariffs.

Pass a mapping from parcel ID to quote for each scenario. Use the same parcel
IDs in both, with `None` for a parcel that has no priced assignment. Provide a
payer for the chosen order and for each fixed parcel. All prices and explicit
handover fees are in kopecks. The store pays each used carrier's handover fee
once, including carriers used by customer-paid parcels.

The result contains the selected order's customer charge, store-paid delivery
and handover totals for the batch, and the longest quoted delivery time for
the selected order when all of its times are known. When a parcel is unpriced,
the totals cover the priced assignments and the result identifies the missing
parcels. The store delta is the proposed minus current total and is available
only when both scenarios are fully priced.

The calculation is read-only. Route selection, buyer approval, and persistence
belong to the surrounding workflow.
