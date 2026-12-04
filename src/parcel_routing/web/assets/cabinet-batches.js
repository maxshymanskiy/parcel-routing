import { action, checkbox, element, errorMessage } from "./cabinet-shared.js";

const list = document.querySelector("#batches-list");
const detail = document.querySelector("#batch-detail");
const newButton = document.querySelector("#batch-new");
const feedback = document.querySelector("#batches-feedback");
const strategies = { MIN_COST: "Найдешевше", FASTEST: "Найшвидше" };

export function createBatchesView(request, showContact, attachPlanning) {
  let selected = null;
  let busy = false;

  async function run(operation) {
    if (busy) return;
    busy = true;
    newButton.disabled = true;
    detail.inert = list.inert = true;
    feedback.textContent = "";
    try {
      await operation();
    } catch (error) {
      feedback.textContent = errorMessage(error, "Дію не виконано. Оновіть дані й повторіть.");
    } finally {
      busy = false;
      newButton.disabled = false;
      detail.inert = list.inert = false;
    }
  }

  async function refreshList() {
    const response = await request("/batches");
    list.replaceChildren();
    for (const batch of response.items) {
      const label = "Партія " + batch.id.slice(0, 8) + " · " + batch.order_count;
      const button = action(label, () => run(() => open(batch.id)));
      button.setAttribute("aria-pressed", String(selected === batch.id));
      list.append(button);
    }
    if (!response.items.length) list.append(element("p", "Партій поки немає.", "muted"));
    return response.items;
  }

  function update(batch, message) {
    render(batch);
    feedback.textContent = message;
  }

  async function open(id) {
    const batch = await request("/batches/" + id);
    selected = id;
    sessionStorage.setItem("parcelRouting.batch", id);
    await refreshList();
    render(batch);
  }

  async function load() {
    return run(async () => {
      const items = await refreshList();
      const remembered = sessionStorage.getItem("parcelRouting.batch");
      if (items.some((batch) => batch.id === remembered)) await open(remembered);
      else detail.replaceChildren();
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
    controls.append(action("Назад", () => batch ? render(batch) : detail.replaceChildren()));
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
        await open(batch.id);
        feedback.textContent = "Передано " + progress.handed_over_count + " з " + progress.parcel_count + " коробок.";
      });
    });
    detail.replaceChildren(form);
  }

  function render(batch) {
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
      update(fresh, "Стратегію змінено. Розрахуйте план для поточної партії.");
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
          await refreshList();
          update(updated, "Замовлення повернено на підготовку.");
        })));
      }
      row.append(buttons);
      detail.append(row);
    }
    if (attachPlanning) attachPlanning({ batch, detail, request, feedback, run, reopen: () => open(batch.id) });
  }

  newButton.addEventListener("click", () => run(() => chooseOrders()));
  return { load, open: (id) => run(() => open(id)) };
}
