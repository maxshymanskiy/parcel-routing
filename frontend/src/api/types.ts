export type Payer = "STORE" | "CUSTOMER";
export type Stage = "accepted" | "preparing" | "batched" | "sent";
export type Strategy = "MIN_COST" | "FASTEST";

export interface OrderLine {
  name: string;
  quantity: number;
  unit_price_kop: number;
}

export interface OrderBase {
  order_id: string;
  external_order_id: string;
  pickup_point_id: string;
  pickup_point_address: string | null;
  delivery_payer: Payer;
  allow_alternatives: boolean;
  /** Packing list sent by the shop; empty for orders accepted before it was required. */
  items: OrderLine[];
}

export interface PreparingOrder extends OrderBase {
  parcel_count: number;
  ready_for_batch: boolean;
}

export interface TransferOrder extends OrderBase {
  batch_id: string;
  handed_over_count: number;
  parcel_count: number;
}

export interface SentParcel extends Parcel {
  handed_over_at: string;
  point_id: string;
  point_address: string | null;
  carrier_code: string | null;
  price_kop: number | null;
  days: number | null;
}

export interface SentOrder extends TransferOrder {
  batch_number: number;
  batch_created_at: string;
  /** At least one box went to a point other than the buyer's own. */
  route_changed: boolean;
  parcels: SentParcel[];
}

export interface Page<T> {
  items: T[];
  next_offset: number | null;
}

export interface Measurements {
  weight_g: number | null;
  length_mm: number | null;
  width_mm: number | null;
  height_mm: number | null;
}

export interface Parcel extends Measurements {
  id: string;
  number: number;
}

export interface PackingSnapshot {
  order_id: string;
  packing_revision: number;
  parcels: Parcel[];
}

export interface BatchParcel extends Parcel {
  handed_over_at: string | null;
}

export interface BatchOrder extends OrderBase {
  packing_revision: number;
  parcels: BatchParcel[];
}

export interface BatchSummary {
  id: string;
  /** Stable number of the batch in the shop, by creation. */
  number: number;
  strategy: Strategy;
  revision: number;
  created_at: string;
  order_count: number;
}

export interface BatchListItem extends BatchSummary {
  locked_count: number;
  parcel_count: number;
  handed_over_count: number;
}

export interface Batch extends BatchSummary {
  /** False once the carrier took every box; the batch then lives in «Відправлені». */
  is_open: boolean;
  orders: BatchOrder[];
}

export interface Issue {
  code: string;
  carrier_code?: string | null;
  fields?: string[];
}

export interface Assignment extends Measurements {
  parcel_id: string;
  number: number;
  point_id: string;
  point_address: string | null;
  carrier_code: string;
  category: string;
  price_kop: number;
  days: number | null;
  distance_m: number | null;
}

export interface PlanOrder {
  order_id: string;
  external_order_id: string;
  assignments: Assignment[];
  offers?: Assignment[];
  issues: Issue[];
  customer_kop: number | null;
  days: number | null;
}

export interface PlanTotals {
  complete: boolean;
  store_total_kop: number;
  store_delivery_kop: number;
  customer_total_kop: number;
  handover_kop: number;
  handover_by_carrier_kop: Record<string, number>;
}

export type Recommendation = "RECOMMENDED" | "MANAGER_DECISION" | "NO_IMPROVEMENT" | "INCOMPLETE";

export interface TrialOption {
  assignments: Assignment[];
  customer_kop: number | null;
  store_batch_kop: number | null;
  store_delta_kop: number | null;
  days: number | null;
  recommendation: Recommendation;
  point_id?: string;
}

export interface Trial {
  current: TrialOption;
  single_point_options: TrialOption[];
  best_single_point: TrialOption | null;
  best_split: TrialOption | null;
  issues: Issue[];
}

export interface Plan {
  orders: PlanOrder[];
  totals: PlanTotals;
  baseline: { totals: PlanTotals; delta_store_kop: number | null } | null;
  coverage_warnings: Issue[];
  trial?: Trial | null;
}

export interface MapPoint {
  id: string;
  carrier_code: string;
  address: string | null;
  latitude: number | null;
  longitude: number | null;
}

export interface Calculation {
  revision: number;
  token: string;
  plan: Plan;
  locked_order_ids: string[];
  initial_tariffs_kop: Record<string, number | null>;
  /** The same batch if every parcel went to the point its buyer chose. */
  initial_totals: PlanTotals | null;
  map_points?: MapPoint[];
}

export type TrialChoice = "best_single_point" | "best_split";

export interface Suggestion {
  order_id: string;
  external_order_id: string;
  /** INITIAL_UNAVAILABLE: the buyer's point cannot take the parcels, so this is a replacement, not a saving. */
  reason: "SAVING" | "INITIAL_UNAVAILABLE";
  choice: TrialChoice;
  token: string;
  current: TrialOption;
  proposed: TrialOption;
  customer_saving_kop: number;
  store_saving_kop: number | null;
}

export interface SuggestionPage {
  revision: number;
  checked_count: number;
  items: Suggestion[];
  skipped: { order_id: string; external_order_id: string; reason: "LOCKED" | "NOT_ALLOWED" | "DECIDED" | "DECLINED" }[];
}

export interface PlanVersionSummary {
  id: string;
  revision: number;
  created_at: string;
}

export interface PlanVersion extends PlanVersionSummary {
  plan: Plan;
  cancelled_order_ids: string[];
}

export interface Registration {
  id: string;
  order_id: string;
  order_external_id?: string | null;
  parcel_ids: string[];
  carrier_code: string;
  point_id: string;
  status: "pending" | "unknown" | "rejected" | "issued";
  tracking_number: string | null;
  error_code: string | null;
}

export interface RegistrationPage {
  revision: number;
  locked_orders: number;
  total_orders: number;
  orders: { order_id: string; external_order_id: string }[];
  drafts: {
    order_id: string;
    parcel_ids: string[];
    carrier_code: string;
    point_id: string;
    point_address: string | null;
    service_code: string;
  }[];
  registrations: Registration[];
}

export interface Integration {
  shop_id: string;
  allowed_origin: string | null;
  widget_url: string;
  has_key: boolean;
  can_manage_key: boolean;
}

export interface Contact {
  name: string;
  phone: string;
}

export interface HandoverProgress {
  order_id: string;
  handed_over_count: number;
  parcel_count: number;
  is_complete: boolean;
  batch_revision: number;
  batch_closed: boolean;
}
