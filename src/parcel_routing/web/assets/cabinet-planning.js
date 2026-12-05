import { action, checkbox, element, errorMessage } from "./cabinet-shared.js";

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

export function attachPlanning({ batch, detail, request, feedback, run, reopen }) {
  const path = "/batches/" + batch.id;
  const section = element("section", "", "form-stack batch-form");
  const toolbar = element("div", "", "queue-choices");
  const planning = element("div", "", "form-stack");
  const history = element("div", "", "form-stack");
  const shipments = element("div", "", "form-stack");
  const trialPanel = element("div", "", "form-stack");
  const status = element("p", "", "notice");
  status.setAttribute("role", "status");
  section.append(element("h2", "План доставки"), toolbar, status, planning, trialPanel, history, shipments);
  detail.append(section);

  function onPlan(data) {
    if (!section.isConnected) return;
    const { revision, token, plan, locked_order_ids } = data;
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
        if (entry?.allow_alternatives) buttons.append(action("Порівняти альтернативи", () => run(() => showTrial(order.order_id))));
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
        feedback.textContent = "План збережено.";
      }), ""));
    }
    planning.replaceChildren(planView(plan, { buttonsFor }), controls);
  }

  async function calculate() {
    planning.replaceChildren();
    trialPanel.replaceChildren();
    status.textContent = "Розраховуємо план…";
    try {
      const result = await request(path + "/calculate", "POST", { revision: batch.revision });
      onPlan(result);
      status.textContent = result.plan.orders.length ? "" : "У партії немає коробок для планування.";
    } catch (error) {
      status.textContent = errorMessage(error, "Не вдалося розрахувати план.");
    }
  }

  async function showTrial(orderId) {
    const data = await request(path + "/calculate", "POST", { revision: batch.revision, order_id: orderId });
    const { revision, token, plan } = data;
    if (!plan.trial) return;
    const entry = batch.orders.find((order) => order.order_id === orderId);
    const options = [
      ["Поточний план", "current"],
      ["Найкращий один пункт", "best_single_point"],
      ["Розподіл між двома пунктами", "best_split"],
    ];
    const reasons = {
      RECOMMENDED: "Є підстава запропонувати покупцю",
      MANAGER_DECISION: "Потребує рішення магазину щодо доплати",
      NO_IMPROVEMENT: "Переваг за заданою стратегією немає",
      INCOMPLETE: "Для порівняння бракує даних",
    };
    const panel = element("div", "", "form-stack");
    panel.append(element("h2", "Проба · " + entry.external_order_id), issueList(plan.trial.issues));
    const decide = (kind, choice, point_id) => run(async () => {
      await request(path + "/orders/" + orderId + "/decisions", "POST", { revision, token, kind, choice, point_id });
      await reopen();
      feedback.textContent = kind === "declined" ? "Відмову збережено. Попередні умови діють." : "Домовленість збережено.";
    });
    function trialCard(label, option, key, pointId) {
      const card = element("article", "", "form-stack batch-form");
      card.append(element("h3", label));
      if (!option?.assignments.length) {
        card.append(element("p", "Варіант недоступний.", "muted"));
        return card;
      }
      card.append(
        element("p", "Покупець · " + amount(option.customer_kop) + " | " + term(option.days)),
        element("p", "Магазин за партію · " + amount(option.store_batch_kop) +
          (option.store_delta_kop === null ? " · неповні дані" : " | Різниця · " + amount(option.store_delta_kop))),
        assignments(option.assignments),
      );
      if (key !== "current") {
        const buttons = element("div", "", "queue-choices");
        card.append(element("p", reasons[option.recommendation], "muted"));
        buttons.append(action("Покупець погодив цей варіант", () => decide("approved", key, pointId)));
        if (key === "best_single_point") {
          buttons.append(action("Покупець вимагає лише цей пункт", () => decide("required", key, pointId)));
        }
        card.append(buttons);
      }
      return card;
    }

    for (const [label, key] of options) panel.append(trialCard(label, plan.trial[key], key));
    const bestPoint = plan.trial.best_single_point?.assignments[0]?.point_id;
    const otherOptions = (plan.trial.single_point_options || []).filter((option) => option.point_id !== bestPoint);
    if (otherOptions.length) {
      const alternatives = element("details", "", "form-stack");
      alternatives.append(element("summary", "Інші доступні пункти"));
      for (const option of otherOptions) {
        const label = option.assignments[0].point_address || "Адресу не вказано";
        alternatives.append(trialCard(label, option, "best_single_point", option.point_id));
      }
      panel.append(alternatives);
    }
    const decisions = element("div", "", "queue-choices");
    decisions.append(
      action("Покупець відмовився", () => decide("declined", null)),
      action("Закрити пробу", () => trialPanel.replaceChildren()),
    );
    panel.append(decisions);
    trialPanel.replaceChildren(panel);
    trialPanel.scrollIntoView({ block: "start" });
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
  if (batch.orders.length) void calculate();
}
