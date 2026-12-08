import type { Batch, BatchOrder, Calculation } from "../api/types";

/** Tariff difference against the order's initial point; positive is a saving. Null when parcels do not match. */
export function orderDeltas(batch: Batch | undefined, calculation: Calculation | undefined) {
  const deltas = new Map<string, number | null>();
  const addresses = new Map<string, string>();
  if (!batch || !calculation) return { deltas, addresses };
  const planned = new Map(calculation.plan.orders.map((order) => [order.order_id, order]));
  for (const order of batch.orders) {
    const plan = planned.get(order.order_id);
    const initial = calculation.initial_tariffs_kop[order.order_id];
    const working = order.parcels.filter((parcel) => !parcel.handed_over_at);
    const ids = new Set(plan?.assignments.map((item) => item.parcel_id));
    const comparable = plan && initial != null && working.length && ids.size === working.length && working.every((parcel) => ids.has(parcel.id));
    deltas.set(order.order_id, comparable ? initial - plan.assignments.reduce((sum, item) => sum + item.price_kop, 0) : null);
    const planAddresses = [...new Set(plan?.assignments.map((item) => item.point_address).filter(Boolean))];
    if (planAddresses.length) addresses.set(order.order_id, planAddresses.join(" / "));
  }
  return { deltas, addresses };
}

export function pendingOrders(batch: Batch | undefined): BatchOrder[] {
  return (batch?.orders ?? []).filter((order) => order.parcels.some((parcel) => !parcel.handed_over_at));
}

export function sum(values: (number | null | undefined)[]) {
  const known = values.filter((value): value is number => value != null);
  return { total: known.length ? known.reduce((a, b) => a + b, 0) : null, partial: known.length > 0 && known.length < values.length };
}
