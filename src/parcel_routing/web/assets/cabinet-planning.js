import { mountPointMap } from "./cabinet-map.js";
import { action, checkbox, element, errorMessage } from "./cabinet-shared.js";

const trialDialog = document.querySelector("#trial-dialog");
const trialTitle = document.querySelector("#trial-title");
const trialStatus = document.querySelector("#trial-status");
const trialContent = document.querySelector("#trial-content");
let activeMap = null;
let trialSequence = 0;

trialDialog.addEventListener("cancel", (event) => {
  if (trialContent.inert) event.preventDefault();
});
trialDialog.addEventListener("close", () => {
  if (trialDialog.open) return;
  trialSequence++;
  activeMap?.destroy();
  activeMap = null;
  trialContent.replaceChildren();
  trialStatus.textContent = "";
});

const money = new Intl.NumberFormat("uk-UA", { style: "currency", currency: "UAH" });
const operators = { novaposhta: "Нова пошта", meest: "Meest", ukrposhta: "Укрпошта" };
const states = {
  pending: "Оформлюється",
  unknown: "Потрібна звірка",
  rejected: "Відхилено",
  issued: "Видано",
};
const issues = {
  POINT_MISSING: "Пункт не знайдено",
  POINT_INACTIVE: "Пункт не працює",
  MISSING_COORDINATES: "Бракує координат для пошуку альтернатив",
  MISSING_MEASUREMENTS: "Бракує вимірів коробки",
  UNKNOWN_POINT_LIMIT: "Обмеження пункту неперевірені",
  POINT_LIMIT_EXCEEDED: "Коробка перевищує ліміт пункту",
  NO_TARIFF_DATA: "Бракує тарифних даних оператора",
  NO_SERVICE: "Для цього пункту бракує налаштованої послуги",
  NO_TARIFF_CATEGORY: "Немає категорії для вимірів коробки",
  NO_TARIFF_PRICE: "Ціну послуги не задано",
  NO_HANDOVER_FEE: "Витрати передачі оператору не задано",
  NO_ALLOWED_ASSIGNMENT: "Бракує допустимого призначення",
  DECISION_REQUIRES_REVIEW: "Умови покупця потребують уточнення",
  NO_COMPARABLE_TIME: "Невідомий порівнюваний строк. Спробуйте «Найдешевше».",
  ALTERNATIVES_NOT_ALLOWED: "Для замовлення зараз недоступні альтернативи.",
};
const measurements = {
  weight_g: "вага",
  length_mm: "довжина",
  width_mm: "ширина",
  height_mm: "висота",
};
const recommendations = {
  RECOMMENDED: "Є підстава запропонувати покупцю",
  MANAGER_DECISION: "Доплата потребує рішення магазину",
  NO_IMPROVEMENT: "Переваг за заданою стратегією немає",
  INCOMPLETE: "Для порівняння бракує даних",
};

function amount(kop) {
  return kop === null || kop === undefined ? "невідомо" : money.format(kop / 100);
}

function term(days) {
  return days === null ? "строк невідомий" : "днів: " + days;
}

function describeIssue(issue) {
  const carrier = operators[issue.carrier_code] || issue.carrier_code;
  const fields = (issue.fields || []).map((field) => measurements[field] || field);
  return [issues[issue.code] || issue.code, carrier, ...fields].filter(Boolean).join(" · ");
}

function issueList(items) {
  if (!items?.length) return element("div");
  const list = element("ul", "", "batch-issues");
  for (const text of new Set(items.map(describeIssue))) list.append(element("li", text));
  return list;
}

function table(headers, items) {
  const wrapper = element("div", "", "table-shell");
  const grid = element("table");
  const header = grid.createTHead().insertRow();
  for (const value of headers) {
    const cell = element("th", value);
    cell.scope = "col";
    header.append(cell);
  }
  const rows = grid.createTBody();
  for (const item of items) {
    const row = rows.insertRow();
    for (const value of item) row.append(element("td", String(value ?? "—")));
  }
  wrapper.append(grid);
  return wrapper;
}

function assignments(rows) {
  if (!rows.length) return element("p", "Призначень поки немає.", "muted");
  return table(
    ["Коробка", "Пункт", "Відстань", "Виміри", "Навчальний тариф", "Строк"],
    rows.map((box) => {
      const sides = [box.length_mm, box.width_mm, box.height_mm];
      const size = sides.every((side) => side != null) ? sides.map((side) => side / 10).join(" × ") + " см" : "";
      return [
        box.number,
        (operators[box.carrier_code] || box.carrier_code) + " · " + (box.point_address || "адресу не вказано"),
        box.distance_m == null ? "—" : box.distance_m + " м",
        (box.weight_g == null ? "" : box.weight_g / 1000 + " кг") + (size ? " · " + size : ""),
        box.category + " · " + amount(box.price_kop),
        term(box.days),
      ];
    }),
  );
}

function showTotals(plan) {
  const totals = plan.totals;
  const card = element("div", "", "form-stack");
  card.append(
    element("p", (totals.complete ? "Разом магазин" : "Часткова сума магазину") + " · " + amount(totals.store_total_kop)),
    element("p", "Тарифи магазину · " + amount(totals.store_delivery_kop) + " | Покупці · " + amount(totals.customer_total_kop)),
    element("p", "Передача · " + amount(totals.handover_kop), "muted"),
  );
  for (const [carrier, cost] of Object.entries(totals.handover_by_carrier_kop)) {
    card.append(element("p", (operators[carrier] || carrier) + " · " + amount(cost), "muted"));
  }
  const baseline = plan.baseline;
  if (baseline) {
    card.append(element(
      "p",
      "Незалежний вибір тарифів · " + amount(baseline.totals.store_total_kop) +
        (baseline.delta_store_kop !== null ? " | Різниця рекомендованого плану · " + amount(baseline.delta_store_kop) : " (часткові дані)"),
    ));
  }
  return card;
}

function planView(plan, { cancelled = [], buttonsFor = null } = {}) {
  const view = element("div", "", "form-stack");
  view.append(showTotals(plan));
  if (plan.coverage_warnings.length) {
    view.append(element("p", "Тарифне покриття неповне.", "notice"), issueList(plan.coverage_warnings));
  }
  for (const order of plan.orders) {
    const card = element("article", "", "form-stack batch-form");
    card.append(element("h3", order.external_order_id));
    if (cancelled.includes(order.order_id)) card.append(element("p", "Згодом скасовано магазином.", "notice"));
    if (order.assignments.length) {
      card.append(element("p", "Сума покупця · " + amount(order.customer_kop) + " | " + term(order.days)));
    }
    card.append(assignments(order.assignments), issueList(order.issues));
    if (order.offers?.length && buttonsFor) {
      const details = element("details");
      details.append(element("summary", "Перевірені тарифи"), assignments(order.offers));
      card.append(details);
    }
    if (buttonsFor) card.append(buttonsFor(order));
    view.append(card);
  }
  return view;
}

export function attachPlanning({ batch, detail, request, feedback, run, showContact, onPlan, onPlanError, reopen }) {
  const path = "/batches/" + batch.id;
  const section = element("section", "", "form-stack batch-form");
  const toolbar = element("div", "", "queue-choices");
  const planning = element("div", "", "form-stack");
  const history = element("div", "", "form-stack");
  const shipments = element("div", "", "form-stack");

  const status = element("p", "", "notice");
  let initialTariffs = {};
  status.setAttribute("role", "status");
  section.append(element("h2", "План доставки"), toolbar, status, planning, history, shipments);
  detail.append(section);

  function renderPlan(data) {
    if (!section.isConnected) return;
    const { revision, token, plan, locked_order_ids } = data;
    initialTariffs = data.initial_tariffs_kop;
    onPlan(batch.id, revision, plan, initialTariffs);
    const buttonsFor = (order) => {
      const buttons = element("div", "", "queue-choices");
      const locked = locked_order_ids.includes(order.order_id);
      const entry = batch.orders.find((item) => item.order_id === order.order_id);
      if (locked) {
        buttons.append(element("p", "Маршрут зафіксовано", "muted"));
        buttons.append(action("Зняти фіксацію", () => run(async () => {
          await request(path + "/orders/" + order.order_id + "/route-lock?revision=" + revision, "DELETE");
          await reopen();
          feedback.textContent = "Фіксацію знято.";
        })));
      } else {
        if (entry?.allow_alternatives) buttons.append(action("Порівняти альтернативи", () => showTrial(order.order_id)));
        if (order.assignments.length) buttons.append(action("Зафіксувати маршрут", () => run(async () => {
          await request(path + "/orders/" + order.order_id + "/route-lock", "POST", { revision, token });
          await reopen();
          feedback.textContent = "Маршрут зафіксовано.";
        })));
      }
      return buttons;
    };
    const controls = element("div", "", "form-stack");
    const coverage = checkbox("Я переглянув попередження щодо тарифного покриття.", "acknowledge");
    if (plan.coverage_warnings.length) controls.append(coverage);
    if (plan.totals.complete && plan.orders.length) {
      controls.append(action("Підтвердити та зберегти план", () => run(async () => {
        const acknowledge_coverage = coverage.querySelector("input").checked;
        const stored = await request(path + "/plan-versions", "POST", { revision, token, acknowledge_coverage });
        displayVersion(stored);
        onPlan(batch.id, stored.revision, stored.plan, initialTariffs, true);
        feedback.textContent = "План збережено.";
      }), ""));
    }
    planning.replaceChildren(planView(plan, { buttonsFor }), controls);
  }

  async function calculate() {
    planning.replaceChildren();
    status.textContent = "Розраховуємо план…";
    try {
      const result = await request(path + "/calculate", "POST", { revision: batch.revision });
      renderPlan(result);
      status.textContent = result.plan.orders.length ? "" : "У партії немає коробок для планування.";
    } catch (error) {
      const message = errorMessage(error, "Не вдалося розрахувати план.");
      status.textContent = message;
      if (section.isConnected) onPlanError(batch.id, batch.revision, message);
    }
  }

  async function showTrial(orderId) {
    const entry = batch.orders.find((order) => order.order_id === orderId);
    if (!entry) return;
    const sequence = ++trialSequence;
    activeMap?.destroy();
    activeMap = null;
    trialContent.replaceChildren();
    trialTitle.textContent = "Пункти отримання · " + entry.external_order_id;
    trialStatus.textContent = "Порівнюємо пункти…";
    if (!trialDialog.open) trialDialog.showModal();

    try {
      const data = await request(path + "/calculate", "POST", { revision: batch.revision, order_id: orderId });
      if (sequence !== trialSequence || !trialDialog.open) return;
      if (!data.plan.trial) {
        trialStatus.textContent = "Для цього замовлення порівняння недоступне.";
        return;
      }
      showTrialResults(entry, data, sequence);
      trialStatus.textContent = "";
    } catch (error) {
      if (sequence === trialSequence && trialDialog.open) {
        trialStatus.textContent = errorMessage(error, "Не вдалося завантажити пункти.");
      }
    }
  }

  function showTrialResults(entry, { revision, token, plan, map_points = [], locked_order_ids }, sequence) {
    const trial = plan.trial;
    const points = new Map(map_points.map((point) => [point.id, point]));
    const initial = points.get(entry.pickup_point_id);
    const canRecord = entry.allow_alternatives && !locked_order_ids.includes(entry.order_id);
    const labelForPoint = (point) => {
      if (!point) return "Адресу не вказано";
      const carrier = operators[point.carrier_code] || point.carrier_code;
      if (point.address?.startsWith(carrier)) return point.address;
      return carrier + " · " + (point.address || "Адресу не вказано");
    };
    const options = [
      { label: "Поточне отримання", option: trial.current, pointIds: [...new Set(trial.current.assignments.map((box) => box.point_id))] },
    ];
    if (!options[0].pointIds.includes(entry.pickup_point_id)) {
      options.unshift({ label: "Початковий пункт", pointIds: [entry.pickup_point_id] });
    }
    const bestId = trial.best_single_point?.assignments[0]?.point_id;
    for (const option of trial.single_point_options) {
      options.push({
        label: (option.point_id === bestId ? "Найкращий один пункт · " : "") + labelForPoint(points.get(option.point_id)),
        option, choice: "best_single_point", pointId: option.point_id, pointIds: [option.point_id],
      });
    }
    if (trial.best_split?.assignments.length) {
      options.push({
        label: "Розподіл між двома пунктами", option: trial.best_split, choice: "best_split",
        pointIds: [...new Set(trial.best_split.assignments.map((box) => box.point_id))],
      });
    }

    const call = action("Контакт покупця", () => showContact(entry));
    const origin = element("p", "Початковий пункт · " + (initial ? labelForPoint(initial) : entry.pickup_point_address || "Адресу не вказано"), "muted");
    const layout = element("div", "", "trial-layout");
    const map = element("div", "", "trial-map-holder");
    const choices = element("div", "", "trial-choices");
    choices.setAttribute("role", "group");
    choices.setAttribute("aria-label", "Варіанти отримання");
    const selected = element("article", "", "trial-option form-stack");
    const buttons = options.map((option, index) => action(option.label, () => select(index)));
    choices.append(...buttons);
    const mapArea = element("div", "", "form-stack");
    mapArea.append(map);
    const comparison = element("div", "", "form-stack");
    comparison.append(choices, selected);
    layout.append(mapArea, comparison);
    trialContent.replaceChildren(origin, call, issueList(trial.issues), layout);
    activeMap = mountPointMap(map, map_points, entry.pickup_point_id, trialDialog.dataset.mapTiles, (id) => {
      const index = options.findIndex((option) => option.pointIds.includes(id));
      if (index >= 0) select(index);
    });
    if (activeMap) {
      mapArea.append(element("p", "Світла позначка — початковий пункт. Натисніть позначку або виберіть пункт зі списку.", "muted"));
    }

    async function decide(kind, choice, point_id) {
      if (trialContent.inert) return;
      trialContent.inert = true;
      const close = trialDialog.querySelector("form button");
      close.disabled = true;
      trialStatus.textContent = "Зберігаємо відповідь покупця…";
      try {
        await request(path + "/orders/" + entry.order_id + "/decisions", "POST", { revision, token, kind, choice, point_id });
        if (sequence === trialSequence && trialDialog.open) trialDialog.close();
        await reopen();
        const message = kind === "declined" ? "Відмову збережено. Попередні умови діють." : "Домовленість збережено.";
        (detail.closest("dialog").open ? feedback : document.querySelector("#cabinet-feedback")).textContent = message;
      } catch (error) {
        if (sequence === trialSequence && trialDialog.open) {
          trialStatus.textContent = errorMessage(error, "Не вдалося зберегти відповідь.");
        }
      } finally {
        trialContent.inert = false;
        close.disabled = false;
      }
    }

    function select(index) {
      const { label, option, choice, pointId, pointIds } = options[index];
      for (const [i, button] of buttons.entries()) button.setAttribute("aria-pressed", String(i === index));
      activeMap?.select(pointIds);
      selected.replaceChildren(element("h3", label));
      if (!option?.assignments.length) {
        selected.append(element("p", "Для цього пункту бракує розрахованого тарифу.", "muted"));
        return;
      }

      const titles = pointIds.map((id) => labelForPoint(points.get(id)));
      const currentIds = new Set(trial.current.assignments.map((assignment) => assignment.parcel_id));
      const sameParcels = currentIds.size === option.assignments.length && option.assignments.every((assignment) => currentIds.has(assignment.parcel_id));
      const customerDelta = sameParcels ? trial.current.customer_kop - option.customer_kop : null;
      selected.append(
        element("p", "Покупець · " + amount(option.customer_kop) + " | " + term(option.days)),
        element("p", "Магазин за партію · " + amount(option.store_batch_kop)),
      );
      if (choice) {
        const distances = [...new Set(option.assignments.map((box) => box.distance_m).filter((distance) => distance > 0))];
        if (distances.length) selected.append(element("p", "Від початкового пункту по прямій · " + distances.map((distance) => distance + " м").join(", "), "muted"));
        const difference = (value, who) => value == null ? "Для порівняння (" + who + ") бракує даних."
          : (value > 0 ? "Економія" : value < 0 ? "Доплата" : "Без різниці") + " (" + who + ")" + (value ? " · " + amount(Math.abs(value)) : "");
        selected.append(
          element("p", difference(customerDelta, "покупець"), customerDelta > 0 ? "saving" : "muted"),
          element("p", difference(option.store_delta_kop === null ? null : -option.store_delta_kop, "магазин"), option.store_delta_kop < 0 ? "saving" : "muted"),
          element("p", recommendations[option.recommendation], "muted"),
        );
        if (canRecord) {
          const controls = element("div", "", "queue-choices");
          controls.append(action("Покупець погодився", () => decide("approved", choice, pointId), ""));
          if (choice === "best_single_point") controls.append(action("Покупець обрав лише цей пункт", () => decide("required", choice, pointId)));
          const copy = action("Скопіювати пропозицію", async () => {
            const payment = entry.delivery_payer === "STORE" ? "Доставку оплачує магазин." : "До сплати за доставку: " + amount(option.customer_kop) + ".";
            const message = "Пропонуємо отримання: " + titles.join("; ") + ". " + payment + " Орієнтовний строк: " + (option.days ?? "невідомий") + (option.days === null ? "." : " дн.");
            try {
              await navigator.clipboard.writeText(message);
              trialStatus.textContent = "Пропозицію скопійовано.";
            } catch {
              trialStatus.textContent = message;
            }
          });
          controls.append(copy);
          selected.append(controls);
        }
      }
      const detail = element("details");
      detail.append(element("summary", "Коробки, тарифи й відстані"), assignments(option.assignments));
      selected.append(detail);
    }

    if (canRecord && options.some((option) => option.choice)) {
      trialContent.append(action("Покупець відмовився", () => decide("declined", null)));
    }
    const best = bestId ? options.findIndex((option) => option.pointId === bestId) : -1;
    select(best < 0 ? 0 : best);
  }

  function displayVersion(version) {
    history.replaceChildren(
      element("h2", "Збережений план"),
      element("p", "Ревізія " + version.revision + " · " + new Date(version.created_at).toLocaleString("uk-UA")),
      planView(version.plan, { cancelled: version.cancelled_order_ids }),
    );
  }

  async function showVersions() {
    const versions = await request(path + "/plan-versions");
    const historyList = element("div", "", "queue-choices");
    if (!versions.length) historyList.append(element("p", "Збережених планів поки немає."));
    for (const version of versions) {
      const label = "Ревізія " + version.revision + " · " + new Date(version.created_at).toLocaleString("uk-UA");
      historyList.append(action(label, () => run(async () => displayVersion(await request(path + "/plan-versions/" + version.id)))));
    }
    history.replaceChildren(element("h2", "Історія планів"), historyList);
    history.scrollIntoView({ block: "start" });
  }

  function shipmentPage(data) {
    const form = element("form", "", "form-stack");
    const byOrder = new Map(batch.orders.map((order) => [order.order_id, order.external_order_id]));
    const boxNumbers = new Map(batch.orders.flatMap((order) => order.parcels.map((box) => [box.id, box.number])));
    form.append(element("p", "Зафіксовано " + data.locked_orders + " з " + data.total_orders + " замовлень."));
    for (const order of data.orders) form.append(checkbox(order.external_order_id, order.order_id));
    if (data.drafts?.length) {
      form.append(table(["Замовлення", "Перевізник", "Коробки", "Пункт"], data.drafts.map((draft) => [
        byOrder.get(draft.order_id),
        operators[draft.carrier_code] || draft.carrier_code,
        draft.parcel_ids.map((id) => boxNumbers.get(id) || id).join(", "),
        draft.point_address || draft.point_id,
      ])));
    }
    if (data.registrations.length) {
      form.append(table(
        ["Замовлення", "Перевізник", "Стан", "Номер накладної"],
        data.registrations.map((registration) => [
          byOrder.get(registration.order_id) || registration.order_external_id || registration.order_id,
          operators[registration.carrier_code] || registration.carrier_code,
          states[registration.status] + (registration.error_code ? " · " + registration.error_code : ""),
          registration.tracking_number,
        ]),
      ));
    }
    const unresolved = new Map(data.registrations
      .filter((record) => record.status === "unknown" || record.status === "pending")
      .map((record) => [record.order_id, record.order_external_id || byOrder.get(record.order_id)]));
    for (const [id, name] of unresolved) {
      form.append(action("Звірити накладні · " + (name || id), () => run(async () => {
        shipmentPage(await request(path + "/shipment-registrations", "POST", {
          revision: data.revision, order_ids: [id],
        }));
        feedback.textContent = "Результати звірки оновлено.";
      })));
    }
    if (data.orders.length) {
      const submit = element("button", "Підтвердити оформлення вибраних накладних");
      submit.type = "submit";
      form.append(submit);
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        const order_ids = [...form.querySelectorAll("input:checked")].map((input) => input.value);
        if (!order_ids.length) {
          feedback.textContent = "Виберіть зафіксовані замовлення.";
          return;
        }
        return run(async () => {
          submit.disabled = true;
          try {
            shipmentPage(await request(path + "/shipment-registrations", "POST", { revision: data.revision, order_ids }));
            feedback.textContent = "Результати оформлення оновлено.";
          } finally {
            submit.disabled = false;
          }
        });
      });
    }
    shipments.replaceChildren(element("h2", "Тестові накладні"), form);
    shipments.scrollIntoView({ block: "start" });
  }

  toolbar.append(
    action("Перерахувати", () => run(calculate)),
    action("Історія планів", () => run(showVersions)),
    action("Тестові накладні", () => run(async () => shipmentPage(await request(path + "/shipment-registrations")))),
  );
  if (batch.orders.some((order) => order.parcels.some((parcel) => !parcel.handed_over_at))) void calculate();
  return { showTrial };
}
