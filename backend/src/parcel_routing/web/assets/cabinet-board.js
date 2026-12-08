import { action, element, errorMessage } from "./cabinet-shared.js";

const collator = new Intl.Collator("uk", { numeric: true, sensitivity: "base" });
const currency = new Intl.NumberFormat("uk-UA", { style: "currency", currency: "UAH" });
const quantity = new Intl.PluralRules("uk-UA");
const search = document.querySelector("#order-search");
const sort = document.querySelector("#order-sort");
const summary = document.querySelector("#board-batch-summary");
const batchName = document.querySelector("#board-batch-name");
const stages = ["accepted", "preparing", "batched", "sent"];

function amount(kop) {
  return currency.format(kop / 100);
}

function parcelLabel(count) {
  const unit = { one: "коробка", few: "коробки", many: "коробок" }[quantity.select(count)];
  return `${count} ${unit}`;
}

function changeLabel(value) {
  if (value === null) return "Бракує даних";
  if (value === 0) return "Без різниці";
  return (value > 0 ? "−" : "+") + amount(Math.abs(value));
}

function comparableTariffs(order, initialTariff, workingParcels) {
  if (!order || initialTariff == null || !workingParcels.length) return null;
  const ids = new Set(order.assignments.map((item) => item.parcel_id));
  if (ids.size !== workingParcels.length || workingParcels.some((parcel) => !ids.has(parcel.id))) return null;
  return initialTariff - order.assignments.reduce((total, item) => total + item.price_kop, 0);
}

function animate(node, frames, duration = 300) {
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    node.animate(frames, { duration, easing: "ease-out" });
  }
}

export function createOrderBoard({ request, openPacking, showContact, compare }) {
  const columns = new Map(stages.map((stage) => [stage, {
    list: document.querySelector(`[data-orders="${stage}"]`),
    status: document.querySelector(`[data-status="${stage}"]`),
    results: document.querySelector(`[data-results="${stage}"]`),
    more: document.querySelector(`[data-more="${stage}"]`),
    count: document.querySelector(`[data-count="${stage}"]`),
    items: [], next: null, pages: 1, version: 0, loading: false,
  }]));
  let batch = null;
  let plan = null;
  let saved = false;
  let deltas = new Map();
  let plannedAddresses = new Map();
  let announcedTotals;

  function card(order, stage) {
    const item = element("li", "", "order-card");
    item.dataset.orderId = order.order_id;
    const title = element("div", "", "order-card-title");
    title.append(element("h3", order.external_order_id));
    if (stage === "batched" && plan) {
      const value = deltas.get(order.order_id) ?? null;
      const payer = order.delivery_payer === "STORE" ? "магазину" : "покупця";
      const label = (value > 0 ? "Економія" : value < 0 ? "Доплата" : "Тариф") + " " + payer;
      const metric = element("div", "", "card-metric");
      const number = element("strong", changeLabel(value), value > 0 ? "saving" : value < 0 ? "increase" : "muted");
      metric.append(element("span", label), number);
      title.append(metric);
    }
    const address = element("p", plannedAddresses.get(order.order_id) || order.pickup_point_address || "Адресу не вказано");
    const details = element("p", "", "order-meta");
    const payer = order.delivery_payer === "STORE" ? "Платить магазин" : "Платить покупець";
    const alternatives = order.allow_alternatives ? "Дозволено альтернативи" : "Лише початковий пункт";
    details.textContent = [order.parcel_count == null ? "" : parcelLabel(order.parcel_count), payer, alternatives].filter(Boolean).join(" · ");
    const controls = element("div", "", "order-actions");
    if (stage === "accepted" || stage === "preparing") {
      const label = stage === "accepted" ? "У підготовку" : "Виміри коробок";
      controls.append(action(label, (event) => openPacking(order, stage, event.currentTarget)));
    }
    if (stage === "batched") controls.append(action("Пункти на карті", () => compare(order)));
    controls.append(action("Контакт", () => showContact(order), "text-button"));
    item.append(title, address, details);
    if (stage === "preparing") {
      const label = order.ready_for_batch ? "Готове до партії" : order.parcel_count ? "Потрібна вага коробок" : "Потрібно додати коробки";
      item.append(element("p", label, order.ready_for_batch ? "order-progress saving" : "order-progress"));
    }
    if (stage === "batched" || stage === "sent") {
      item.append(element("p", `Передано ${order.handed_over_count} з ${order.parcel_count}`, "order-progress"));
    }
    item.append(controls);
    return item;
  }

  function render(stage, { animateChanges = false } = {}) {
    const column = columns.get(stage);
    const active = document.activeElement;
    const oldCard = active?.closest("[data-order-id]");
    const actionIndex = oldCard ? [...oldCard.querySelectorAll("button")].indexOf(active) : -1;
    const previous = new Map([...column.list.children].map((item) => [item.dataset.orderId, item.querySelector(".card-metric strong")?.textContent]));
    const query = stage === "sent" ? "" : search.value.trim().toLocaleLowerCase("uk");
    const items = column.items.filter((order) => !query || [order.external_order_id, order.pickup_point_address, plannedAddresses.get(order.order_id)]
      .some((value) => value?.toLocaleLowerCase("uk").includes(query)));
    if (stage !== "sent" && sort.value === "number") items.sort((a, b) => collator.compare(a.external_order_id, b.external_order_id));
    const cards = items.map((order) => card(order, stage));
    column.list.replaceChildren(...cards);
    if (column.count) column.count.value = items.length + (column.next !== null && !query ? "+" : "");
    if (column.more) column.more.hidden = column.next === null;
    if (!column.loading) {
      column.status.textContent = column.error || (items.length ? "" : query ? "Збігів серед завантажених замовлень немає."
        : stage === "batched" ? (batch ? "У цій партії немає замовлень до передачі." : "Виберіть або створіть партію.")
        : stage === "sent" ? "Відправлених замовлень поки немає." : "Замовлень поки немає.");
    }
    if (oldCard?.parentElement === null && actionIndex >= 0) {
      const nextCard = cards.find((item) => item.dataset.orderId === oldCard.dataset.orderId);
      (nextCard?.querySelectorAll("button")[actionIndex] || search).focus({ preventScroll: true });
    }
    if (animateChanges) {
      for (const item of cards) {
        const metric = item.querySelector(".card-metric");
        if (metric && metric.querySelector("strong").textContent !== previous.get(item.dataset.orderId)) {
          animate(metric, [{ opacity: .25, transform: "translateY(4px)" }, { opacity: 1, transform: "translateY(0)" }]);
        } else if (!previous.has(item.dataset.orderId)) {
          animate(item, [{ opacity: .45 }, { opacity: 1 }], 180);
        }
      }
    }
  }

  async function load(stage, { append = false, showProgress = true } = {}) {
    const column = columns.get(stage);
    if (append && (column.loading || column.next === null)) return;
    const current = ++column.version;
    column.loading = true;
    column.error = "";
    if (showProgress) column.status.textContent = "Завантажуємо замовлення…";
    column.results.setAttribute("aria-busy", "true");
    if (column.more) column.more.disabled = true;
    try {
      const loaded = [];
      let offset = append ? column.next : 0;
      let pages = append ? 1 : column.pages;
      let pageCount = append ? column.pages : 0;
      while (pages-- > 0 && offset !== null) {
        const page = await request(`/orders?state=${stage}&limit=20&offset=${offset}`);
        if (column.version !== current) return;
        loaded.push(...page.items);
        offset = page.next_offset;
        pageCount++;
      }
      column.items = append ? [...column.items, ...loaded] : loaded;
      column.next = offset;
      column.pages = pageCount;
    } catch (error) {
      if (column.version !== current) return;
      column.error = errorMessage(error, "Не вдалося завантажити замовлення.");
    } finally {
      if (column.version === current) {
        column.loading = false;
        column.results.removeAttribute("aria-busy");
        if (column.more) column.more.disabled = false;
        render(stage, { animateChanges: true });
      }
    }
  }

  function batchSummary() {
    summary.hidden = !batch;
    if (!batch) {
      summary.replaceChildren();
      return;
    }
    const working = columns.get("batched").items;
    const pendingBoxes = working.reduce((total, order) => total + order.parcel_count - order.handed_over_count, 0);
    const heading = element("div", "", "summary-heading");
    const text = plan ? (saved ? "Збережений план" : "Поточний розрахунок") : "Підсумок партії";
    heading.append(element("h3", text), element("p", `До передачі: ${parcelLabel(pendingBoxes)}`, "muted"));
    const comparison = element("p", "", "summary-basis");
    summary.replaceChildren(heading);
    if (plan) {
      const totals = plan.totals;
      const delta = plan.baseline.delta_store_kop;
      const values = working.map((order) => deltas.get(order.order_id)).filter((value) => value != null);
      const savings = values.length ? values.reduce((total, value) => total + value, 0) : null;
      const partial = values.length > 0 && values.length !== working.length;
      const cost = element("div", "", "summary-cost");
      const lead = savings > 0 ? "Економія на тарифах" : savings < 0 ? "Доплата за тарифами" : "Різниця тарифів";
      cost.append(element("span", lead + (partial ? " (частково)" : "")), element("strong", savings === null ? "Неповні дані" : amount(Math.abs(savings)), savings > 0 ? "saving" : savings < 0 ? "increase" : ""));
      const breakdown = element("dl", "", "summary-breakdown");
      for (const [payer, label] of [["STORE", "Тарифи магазину"], ["CUSTOMER", "Тарифи покупців"]]) {
        const group = working.filter((order) => order.delivery_payer === payer);
        if (!group.length) continue;
        const values = group.map((order) => deltas.get(order.order_id)).filter((value) => value != null);
        const partial = values.length > 0 && values.length !== group.length;
        const sum = values.length ? values.reduce((total, value) => total + value, 0) : null;
        breakdown.append(element("dt", label + " до початкових" + (partial ? " (частково)" : "")),
          element("dd", changeLabel(sum), sum > 0 ? "saving" : sum < 0 ? "increase" : ""));
      }
      breakdown.append(element("dt", totals.complete ? "Витрати магазину" : "Витрати магазину (частково)"), element("dd", amount(totals.store_total_kop)),
        element("dt", "З них передача"), element("dd", amount(totals.handover_kop)),
        element("dt", totals.complete ? "Сума покупців" : "Сума покупців (частково)"), element("dd", amount(totals.customer_total_kop)),
        element("dt", "Різниця за партію (магазин)"), element("dd", changeLabel(delta === null ? null : -delta)));
      comparison.textContent = "Картки порівнюють тарифи з початковим пунктом. Різницю за партію обчислено від незалежного вибору тарифів з урахуванням передачі.";
      summary.append(cost, breakdown, comparison);
      if (plan.coverage_warnings.length) summary.append(element("p", "Тарифне покриття неповне.", "summary-basis"));
      if (announcedTotals !== `${batch.id}:${batch.revision}:${savings}`) {
        animate(cost, [{ opacity: .3, transform: "translateY(3px)" }, { opacity: 1, transform: "translateY(0)" }]);
        announcedTotals = `${batch.id}:${batch.revision}:${savings}`;
      }
    } else if (working.length) {
      summary.append(element("p", "Суми з’являться після розрахунку плану.", "summary-basis"));
    }
  }

  function setBatch(snapshot) {
    if (batch?.id !== snapshot?.id || batch?.revision !== snapshot?.revision) {
      plan = null;
      deltas = new Map();
      plannedAddresses = new Map();
      saved = false;
    }
    batch = snapshot;
    columns.get("batched").error = "";
    batchName.textContent = batch ? "Партія " + batch.id.slice(0, 8) : "Виберіть робочу партію";
    columns.get("batched").items = (batch?.orders || []).filter((order) => order.parcels.some((parcel) => !parcel.handed_over_at))
      .map((order) => ({ ...order, parcel_count: order.parcels.length, handed_over_count: order.parcels.filter((parcel) => parcel.handed_over_at).length }));
    render("batched", { animateChanges: true });
    batchSummary();
  }

  function setPlan(batchId, revision, result, initialTariffs, isSaved = false) {
    if (batch?.id !== batchId || batch.revision !== revision) return;
    plan = result;
    saved = isSaved;
    const current = new Map(result.orders.map((order) => [order.order_id, order]));
    plannedAddresses = new Map(result.orders.map((order) => [order.order_id, [...new Set(
      order.assignments.map((assignment) => assignment.point_address).filter(Boolean),
    )].join(" / ")]));
    deltas = new Map(batch.orders.map((order) => [order.order_id, comparableTariffs(
      current.get(order.order_id), initialTariffs[order.order_id], order.parcels.filter((parcel) => !parcel.handed_over_at),
    )]));
    columns.get("batched").error = "";
    render("batched", { animateChanges: true });
    batchSummary();
  }

  for (const [stage, column] of columns) column.more?.addEventListener("click", () => load(stage, { append: true }));
  const filter = () => stages.filter((stage) => stage !== "sent").forEach((stage) => render(stage));
  search.addEventListener("input", filter);
  sort.addEventListener("change", filter);

  return {
    load, setBatch, setPlan,
    setPlanError(batchId, revision, message) {
      if (batch?.id !== batchId || batch.revision !== revision) return;
      columns.get("batched").error = message;
      render("batched");
    },
    seed(page) {
      const first = columns.get("accepted");
      first.items = page.items;
      first.next = page.next_offset;
      render("accepted", { animateChanges: true });
      void load("preparing");
    },
    reset() {
      search.value = "";
      sort.value = "default";
      setBatch(null);
      announcedTotals = undefined;
      for (const column of columns.values()) {
        column.version++;
        column.items = [];
        column.next = null;
        column.pages = 1;
        column.loading = false;
        column.error = "";
        column.results.removeAttribute("aria-busy");
        column.list.replaceChildren();
        column.status.textContent = "";
        if (column.count) column.count.value = "0";
        if (column.more) {
          column.more.hidden = true;
          column.more.disabled = false;
        }
      }
    },
  };
}
