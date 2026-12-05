import { action, checkbox, element, errorMessage } from "./cabinet-shared.js";

const list = document.querySelector("#batches-list");
const detail = document.querySelector("#batch-detail");
const newButton = document.querySelector("#batch-new");
const manageButton = document.querySelector("#batch-tools");
const dialog = document.querySelector("#batch-dialog");
const feedback = document.querySelector("#batches-feedback");
const boardFeedback = document.querySelector("#cabinet-feedback");
const strategies = { MIN_COST: "Найдешевше", FASTEST: "Найшвидше" };

export function createBatchesView({ request, showContact, attachPlanning, refreshOrderQueue, onSnapshot, onPlan, onPlanError }) {
  let selected = null;
  let snapshot = null;
  let planning = null;
  let running = null;

  function setBusy(busy) {
    newButton.disabled = list.disabled = busy;
    manageButton.disabled = busy || snapshot === null;
    detail.inert = busy;
    detail.setAttribute("aria-busy", String(busy));
  }

  async function run(operation) {
    if (running) return;
    const current = Symbol();
    running = current;
    setBusy(true);
    feedback.textContent = "";
    try {
      await operation();
    } catch (error) {
      if (running === current) {
        list.value = selected || "";
        const target = dialog.open ? feedback : boardFeedback;
        target.textContent = errorMessage(error, "Дію не виконано. Оновіть дані й повторіть.");
      }
    } finally {
      if (running === current) {
        running = null;
        setBusy(false);
      }
    }
  }

  async function refreshList() {
    const response = await request("/batches");
    const placeholder = element("option", response.items.length ? "Виберіть партію" : "Партій поки немає");
    placeholder.value = "";
    placeholder.disabled = true;
    list.replaceChildren(placeholder);
    for (const batch of response.items) {
      const option = element("option", "Партія " + batch.id.slice(0, 8) + " · " + batch.order_count);
      option.value = batch.id;
      list.append(option);
    }
    list.value = response.items.some((batch) => batch.id === selected) ? selected : "";
    return response.items;
  }

  function update(batch, message) {
    render(batch);
    feedback.textContent = message;
  }

  async function open(id) {
    const batch = await request("/batches/" + id);
    if (![...list.options].some((option) => option.value === id)) await refreshList();
    selected = id;
    list.value = id;
    sessionStorage.setItem("parcelRouting.batch", id);
    render(batch);
  }

  async function load() {
    return run(async () => {
      const items = await refreshList();
      const remembered = selected || sessionStorage.getItem("parcelRouting.batch");
      const current = items.find((batch) => batch.id === remembered) || items[0];
      if (current) await open(current.id);
      else {
        selected = null;
        snapshot = planning = null;
        detail.replaceChildren();
        onSnapshot(null);
      }
    });
  }

  async function availableOrders() {
    const items = [];
    let offset = 0;
    while (offset !== null) {
      const page = await request("/orders?state=preparing&limit=100&offset=" + offset);
      items.push(...page.items);
      offset = page.next_offset;
    }
    return items;
  }

  async function chooseOrders(batch = null) {
    const orders = await availableOrders();
    const form = element("form", "", "form-stack batch-form");
    form.append(element("h2", batch ? "Додати замовлення" : "Нова партія"));
    if (!orders.length) {
      form.append(element("p", "Підготуйте замовлення та збережіть вагу кожної коробки."));
    }
    for (const order of orders) {
      const choice = checkbox(order.external_order_id + " · " + (order.pickup_point_address || ""), order.order_id);
      if (order.ready_for_batch === false) {
        choice.querySelector("input").disabled = true;
        choice.append(" · бракує вимірів");
      }
      form.append(choice);
    }
    const controls = element("div", "", "queue-choices");
    if (orders.length) {
      const submit = element("button", batch ? "Додати вибрані" : "Створити партію");
      submit.type = "submit";
      controls.append(submit);
    }
    controls.append(action("Назад", () => snapshot ? render(snapshot) : dialog.close()));
    form.append(controls);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const order_ids = [...form.querySelectorAll("input:checked")].map((item) => item.value);
      if (!order_ids.length) {
        feedback.textContent = "Виберіть щонайменше одне замовлення.";
        return;
      }
      return run(async () => {
        const created = batch
          ? await request("/batches/" + batch.id + "/orders", "POST", { revision: batch.revision, order_ids })
          : await request("/batches", "POST", { order_ids });
        refreshOrderQueue();
        selected = created.id;
        sessionStorage.setItem("parcelRouting.batch", selected);
        await refreshList();
        update(created, batch ? "Замовлення додано." : "Партію створено.");
      });
    });
    detail.replaceChildren(form);
  }

  function handoverForm(batch, order) {
    const form = element("form", "", "form-stack batch-form");
    form.append(element("h3", "Передача · " + order.external_order_id));
    for (const parcel of order.parcels.filter((item) => !item.handed_over_at)) {
      form.append(checkbox("Коробка " + parcel.number, parcel.id));
    }
    const submit = element("button", "Підтвердити передачу");
    submit.type = "submit";
    const controls = element("div", "", "queue-choices");
    controls.append(submit, action("Назад", () => render(batch)));
    form.append(controls);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const parcel_ids = [...form.querySelectorAll("input:checked")].map((item) => item.value);
      if (!parcel_ids.length) {
        feedback.textContent = "Виберіть передані коробки.";
        return;
      }
      return run(async () => {
        const progress = await request("/orders/" + order.order_id + "/handover", "POST", { parcel_ids });
        refreshOrderQueue();
        await open(batch.id);
        feedback.textContent = "Передано " + progress.handed_over_count + " з " + progress.parcel_count + " коробок.";
      });
    });
    detail.replaceChildren(form);
  }

  function render(batch) {
    snapshot = batch;
    onSnapshot(batch);
    const path = "/batches/" + batch.id;
    const char = batch.id.slice(0, 8);
    const title = element("div", "", "section-header");
    title.append(element("h2", "Партія " + char), action("Оновити партію", () => run(() => open(batch.id))));
    const controls = element("div", "", "queue-choices");
    controls.append(action("Додати замовлення", () => run(() => chooseOrders(batch))));
    const strategy = element("label", "", "batch-select");
    strategy.append("Стратегія");
    const select = element("select");
    for (const [code, label] of Object.entries(strategies)) {
      const option = element("option", label);
      option.value = code;
      select.append(option);
    }
    select.value = batch.strategy;
    select.addEventListener("change", () => run(async () => {
      const fresh = await request(path, "PATCH", { revision: batch.revision, strategy: select.value });
      update(fresh, "Стратегію змінено.");
    }));
    strategy.append(select);
    detail.replaceChildren(title, controls, strategy);
    if (!batch.orders.length) detail.append(element("p", "До партії ще не додано замовлень.", "muted"));
    for (const order of batch.orders) {
      const row = element("article", "", "form-stack batch-form");
      const count = order.parcels.filter((parcel) => parcel.handed_over_at).length;
      row.append(element("h3", order.external_order_id));
      row.append(element("p", order.pickup_point_address || "Адреса не вказана"));
      row.append(element("p", "Передано " + count + " з " + order.parcels.length + " коробок", "muted"));
      const buttons = element("div", "", "queue-choices");
      buttons.append(action("Контакт покупця", () => showContact(order)));
      if (count < order.parcels.length) {
        buttons.append(action("Позначити передачу", () => handoverForm(batch, order)));
      }
      if (!count) {
        buttons.append(action("Повернути на підготовку", () => run(async () => {
          const updated = await request(path + "/orders/" + order.order_id + "?revision=" + batch.revision, "DELETE");
          refreshOrderQueue();
          await refreshList();
          update(updated, "Замовлення повернено на підготовку.");
        })));
      }
      row.append(buttons);
      detail.append(row);
    }
    planning = attachPlanning({ batch, detail, request, feedback, run, showContact, onPlan, onPlanError, reopen: () => open(batch.id) });
  }

  newButton.addEventListener("click", () => {
    detail.replaceChildren();
    dialog.showModal();
    void run(() => chooseOrders());
  });
  manageButton.addEventListener("click", () => {
    if (snapshot && !detail.querySelector("section")) render(snapshot);
    dialog.showModal();
  });
  list.addEventListener("change", () => run(() => open(list.value)));
  return {
    load,
    compare: (order) => planning?.showTrial(order.order_id),
    reset() {
      running = selected = null;
      snapshot = planning = null;
      if (dialog.open) dialog.close();
      list.replaceChildren();
      detail.replaceChildren();
      feedback.textContent = "";
      setBusy(false);
    },
  };
}
