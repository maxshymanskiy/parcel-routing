import type { Calculation } from "../api/types";

/** Whole delivery price of the working parcels (shop and buyers) and the saving against the buyers' own points. */
export function economy(calculation: Calculation | undefined) {
  const totals = calculation?.plan.totals;
  const initial = calculation?.initial_totals;
  if (!totals) return null;
  const total = totals.store_total_kop + totals.customer_total_kop;
  const before = initial ? initial.store_total_kop + initial.customer_total_kop : null;
  const comparable = before != null && totals.complete && !!initial?.complete;
  return {
    total,
    store: totals.store_total_kop,
    customer: totals.customer_total_kop,
    complete: totals.complete,
    before,
    saving: comparable ? before - total : null,
    /** Services at the buyers' points that price by size cannot be compared without box sides. */
    missingSizes: !!calculation?.plan.orders.some((order) => order.issues.some((issue) => issue.code === "MISSING_MEASUREMENTS")),
  };
}
