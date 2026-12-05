import { createBatchesView } from "./cabinet-batches.js";
import { attachPlanning } from "./cabinet-planning.js";
import { action, element, errorMessage, secretField } from "./cabinet-shared.js";

const api = "/api/v1/cabinet";
const feedback = document.querySelector("#cabinet-feedback");
const loginPanel = document.querySelector("#login-panel");
const queuePanel = document.querySelector("#queue-panel");
const loginForm = document.querySelector("#login-form");
const logout = document.querySelector("#logout");
const refresh = document.querySelector("#refresh-orders");
const more = document.querySelector("#more-orders");
const table = document.querySelector("#orders-table");
const rows = document.querySelector("#orders");
const queueTitle = document.querySelector("#queue-title");
const queueChoices = document.querySelectorAll("[data-queue]");
const packingDialog = document.querySelector("#packing-dialog");
const packingForm = document.querySelector("#packing-form");
const packingTitle = document.querySelector("#packing-title");
const packingBoxes = document.querySelector("#packing-boxes");
const packingFeedback = document.querySelector("#packing-feedback");
const addParcel = document.querySelector("#add-parcel");
const closePacking = document.querySelector("#close-packing");
const savePacking = document.querySelector("#save-packing");
const fields = [
  { name: "weight_g", label: "Вага, кг", scale: 1000 },
  { name: "length_mm", label: "Довжина, см", scale: 10 },
  { name: "width_mm", label: "Ширина, см", scale: 10 },
  { name: "height_mm", label: "Висота, см", scale: 10 },
];
const navigation = document.querySelector("#cabinet-nav");
const panels = {
  orders: queuePanel,
  batches: document.querySelector("#batches-panel"),
  integration: document.querySelector("#integration-panel"),
};
const queueTitles = {
  accepted: "Нові",
  preparing: "Підготовка",
  batched: "У партіях",
  sent: "Відправлені",
};
const integrationContent = document.querySelector("#integration-content");
const contactDialog = document.querySelector("#contact-dialog");
const batches = createBatchesView(request, showContact, attachPlanning);
let panel = sessionStorage.getItem("parcelRouting.panel") || "orders";
let initialized = false;
let nextOffset = null;
let busy = false;
let queue = "accepted";
let openingPacking = false;
let packingOrder = null;
let packingRevision = null;
let savingPacking = false;

function showLogin(message = "") {
  feedback.textContent = message;
  loginPanel.hidden = false;
  navigation.hidden = true;
  for (const section of Object.values(panels)) section.hidden = true;
  logout.hidden = true;
  initialized = false;
  rows.replaceChildren();
  integrationContent.replaceChildren();
  more.hidden = true;
}

function orderRow(order) {
  const row = document.createElement("tr");
  for (const value of [
    order.external_order_id,
    order.pickup_point_address || "Адреса не вказана",
    order.delivery_payer === "STORE" ? "Магазин" : "Покупець",
    order.allow_alternatives ? "Дозволено" : "Без заміни",
  ]) {
    const cell = document.createElement("td");
    cell.textContent = value;
    row.append(cell);
  }
  const actions = element("td");
  const buttons = element("div", "", "queue-choices");
  if (queue === "accepted" || queue === "preparing") {
    const label = queue === "accepted" ? "Взяти в підготовку" : "Пакунки";
    buttons.append(action(label, (event) => openOrderPacking(order, event.currentTarget)));
  }
  if (queue === "batched" || queue === "sent") {
    actions.append(element("p", "Передано " + order.handed_over_count + " з " + order.parcel_count));
    if (order.batch_id) {
      buttons.append(action("Відкрити партію", async () => {
        selectPanel("batches");
        await batches.open(order.batch_id);
      }));
    }
  }
  buttons.append(action("Контакт покупця", () => showContact(order)));
  actions.append(buttons);
  row.append(actions);
  return row;
}

async function loadOrders(offset = 0) {
  if (busy) return;
  busy = true;
  refresh.disabled = more.disabled = logout.disabled = true;
  for (const choice of queueChoices) choice.disabled = true;
  feedback.textContent = "Завантажуємо замовлення…";
  try {
    const response = await fetch(api + "/orders?limit=20&offset=" + offset + "&state=" + queue);
    if (response.status === 401) return showLogin();
    if (response.status === 403) {
      showLogin("Доступ до магазину вимкнено.");
      logout.hidden = false;
      return;
    }
    if (!response.ok) throw new Error("orders");
    const page = await response.json();
    loginPanel.hidden = true;
    navigation.hidden = false;
    logout.hidden = false;
    if (!initialized) {
      initialized = true;
      selectPanel(panel);
      if (panel === "batches") void batches.load();
      if (panel === "integration") void showIntegration();
    }
    if (offset === 0) rows.replaceChildren();
    rows.append(...page.items.map(orderRow));
    table.hidden = rows.children.length === 0;
    if (panel === "orders") feedback.textContent = table.hidden
      ? "У цій черзі поки немає замовлень."
      : "";
    nextOffset = page.next_offset;
    more.hidden = nextOffset === null;
  } catch {
    feedback.textContent = "Не вдалося завантажити замовлення. Оновіть сторінку або спробуйте ще раз.";
  } finally {
    busy = false;
    refresh.disabled = more.disabled = logout.disabled = false;
    for (const choice of queueChoices) choice.disabled = false;
  }
}

function setQueue(state) {
  if (state !== queue) {
    rows.replaceChildren();
    table.hidden = more.hidden = true;
    nextOffset = null;
  }
  queue = state;
  queueTitle.textContent = queueTitles[state];
  for (const choice of queueChoices) {
    choice.setAttribute("aria-pressed", String(choice.dataset.queue === state));
  }
  return loadOrders();
}

function selectPanel(next) {
  panel = Object.hasOwn(panels, next) ? next : "orders";
  sessionStorage.setItem("parcelRouting.panel", panel);
  if (panel !== "integration") integrationContent.replaceChildren();
  feedback.textContent = "";
  for (const [id, section] of Object.entries(panels)) section.hidden = id !== panel;
  for (const button of navigation.querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.panel === panel));
  }
}

async function request(path, method = "GET", body) {
  const options = { method };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(api + path, options);
  const payload = response.status === 204 ? null : await response.json();
  if (response.status === 401 || response.status === 403) {
    showLogin(response.status === 401 ? "Увійдіть ще раз." : "Доступ до магазину вимкнено.");
  }
  if (!response.ok) {
    const error = new Error("Cabinet request failed");
    error.detail = payload?.detail;
    throw error;
  }
  return payload;
}

async function showContact(order) {
  try {
    const contact = await request("/orders/" + order.order_id + "/contact");
    document.querySelector("#contact-title").textContent = "Контакт · " + order.external_order_id;
    document.querySelector("#contact-name").textContent = contact.name;
    document.querySelector("#contact-phone").textContent = contact.phone;
    if (!contactDialog.open) contactDialog.showModal();
  } catch (error) {
    feedback.textContent = errorMessage(error, "Не вдалося завантажити контакт.");
  }
}
contactDialog.addEventListener("close", () => {
  document.querySelector("#contact-name").textContent = "";
  document.querySelector("#contact-phone").textContent = "";
});

function integrationKeyControls(integration) {
  const controls = element("div", "", "form-stack");
  if (!integration.can_manage_key) return controls;
  const status = element("p", integration.has_key ? "Приватний ключ активний." : "Приватний ключ ще не створено.");
  const message = element("p", "", "notice");
  message.setAttribute("role", "status");
  const button = action(integration.has_key ? "Замінити API-ключ" : "Створити API-ключ", async () => {
    if (integration.has_key && !window.confirm("Старий ключ одразу перестане працювати. Замінити його?")) return;
    button.disabled = true;
    message.textContent = "";
    try {
      const result = await request("/integration/key", "POST", {replace: integration.has_key});
      if (!controls.isConnected) return;
      controls.replaceChildren(
        element("p", "Ключ створено. Скопіюйте його зараз і збережіть у налаштуваннях сервера магазину. Після закриття розділу повторно його переглянути не можна.", "notice"),
        secretField("Приватний API-ключ", result.key),
      );
    } catch (error) {
      message.textContent = error.detail === "SHOP_KEY_STATE_CHANGED"
        ? "Стан ключа змінився. Відкрийте розділ «Інтеграція» ще раз."
        : "Не вдалося створити ключ. Оновіть стан інтеграції перед повтором.";
    } finally {
      button.disabled = false;
    }
  });
  controls.append(status, button, message);
  return controls;
}

async function showIntegration() {
  const content = integrationContent;
  const loading = element("p", "Завантажуємо налаштування…");
  content.replaceChildren(loading);
  try {
    const integration = await request("/integration");
    if (!loading.isConnected) return;
    const routing = new URL(integration.widget_url);
    const documentation = element("a", "Відкрити партнерський довідник");
    documentation.href = "/docs/partner-api.html";
    const receiver = integration.allowed_origin || "Очікує налаштування";
    content.replaceChildren(
      element("h2", "Віджет"),
      documentation,
      element("p", "Ідентифікатор магазину · " + integration.shop_id),
      element("p", "Дозволений origin · " + receiver),
      element("pre", '<iframe src="' + routing.href + '" title="Вибір пункту доставки"></iframe>'),
      element("p", "Сторінка магазину перевіряє джерело iframe та origin " + routing.origin + ". Повідомлення delivery.selected містить delivery_id, чинний 30 хвилин."),
      element("h2", "Події з сервера магазину"),
      integrationKeyControls(integration),
      element("p", "Приватний ключ інтеграції додавайте в Authorization: Bearer <shop-key> у серверних запитах."),
      element("pre", 'POST ' + routing.origin + '/api/v1/orders\n' + JSON.stringify({
        delivery_id: "ідентифікатор з віджета",
        external_order_id: "DEMO-1042",
        delivery_payer: "CUSTOMER",
        allow_alternatives: false,
        contact: { name: "Тестовий покупець", phone: "+380000000001" },
      }, null, 2)),
      element("pre", 'POST ' + routing.origin + '/api/v1/orders/cancellations\n{"external_order_id":"DEMO-1042"}'),
      element("p", "Передайте покупку після оформлення. Для повтору використайте той самий номер і ті самі початкові дані. Скасування передавайте за номером магазину."),
    );
  } catch (error) {
    if (loading.isConnected) content.replaceChildren(element("p", errorMessage(error, "Не вдалося завантажити інтеграцію."), "notice"));
  }
}

navigation.addEventListener("click", (event) => {
  const target = event.target.closest("button[data-panel]");
  if (!target) return;
  selectPanel(target.dataset.panel);
  if (panel === "orders") void loadOrders();
  if (panel === "batches") void batches.load();
  if (panel === "integration") void showIntegration();
});

function renumberBoxes() {
  for (const [index, box] of Array.from(packingBoxes.children).entries()) {
    box.querySelector("legend").textContent = "Коробка " + (index + 1);
  }
}

function appendBox(parcel = {}) {
  const box = document.createElement("fieldset");
  box.className = "packing-box";
  box.dataset.parcelId = parcel.id || "";
  box.append(document.createElement("legend"));
  for (const field of fields) {
    const label = document.createElement("label");
    label.textContent = field.label;
    const input = document.createElement("input");
    input.name = field.name;
    input.type = "number";
    input.inputMode = "decimal";
    input.step = input.min = String(1 / field.scale);
    input.max = String(2147483647 / field.scale);
    input.value = parcel[field.name] == null ? "" : String(parcel[field.name] / field.scale);
    label.append(input);
    box.append(label);
  }
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "text-button";
  remove.textContent = "Вилучити коробку";
  remove.addEventListener("click", () => {
    box.remove();
    renumberBoxes();
  });
  box.append(remove);
  packingBoxes.append(box);
  renumberBoxes();
}

function renderPacking(snapshot) {
  packingRevision = snapshot.packing_revision;
  packingBoxes.replaceChildren();
  for (const parcel of snapshot.parcels) appendBox(parcel);
}

async function openOrderPacking(order, button) {
  if (busy || openingPacking) return;
  openingPacking = true;
  button.disabled = true;
  refresh.disabled = more.disabled = logout.disabled = true;
  for (const choice of queueChoices) choice.disabled = true;
  const starting = queue === "accepted";
  const orderUrl = api + "/orders/" + order.order_id;
  try {
    const response = await fetch(orderUrl + (starting ? "/preparation" : "/parcels"), {
      method: starting ? "POST" : "GET",
    });
    if (response.status === 401) return showLogin("Увійдіть ще раз.");
    if (!response.ok) throw new Error("packing");
    packingOrder = order;
    packingTitle.textContent = "Пакунки · " + order.external_order_id;
    packingFeedback.textContent = "";
    renderPacking(await response.json());
    packingDialog.showModal();
    if (starting) await setQueue("preparing");
  } catch {
    feedback.textContent = "Не вдалося відкрити підготовку. Оновіть список замовлень.";
  } finally {
    openingPacking = false;
    button.disabled = false;
    refresh.disabled = more.disabled = logout.disabled = false;
    for (const choice of queueChoices) choice.disabled = false;
  }
}

addParcel.addEventListener("click", () => appendBox());
closePacking.addEventListener("click", () => packingDialog.close());
packingDialog.addEventListener("cancel", (event) => {
  if (savingPacking) event.preventDefault();
});
packingForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!packingOrder || savingPacking) return;

  const parcels = Array.from(packingBoxes.children, (box) => {
    const parcel = {};
    if (box.dataset.parcelId) parcel.id = box.dataset.parcelId;
    for (const {name, scale} of fields) {
      const input = box.querySelector("[name=" + name + "]");
      parcel[name] = input.value === "" ? null : Math.round(input.valueAsNumber * scale);
    }
    return parcel;
  });
  savingPacking = true;
  for (const element of packingForm.elements) element.disabled = true;
  packingFeedback.textContent = "Зберігаємо виміри…";
  try {
    const response = await fetch(api + "/orders/" + packingOrder.order_id + "/parcels", {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({packing_revision: packingRevision, parcels}),
    });
    if (response.status === 401) {
      packingDialog.close();
      return showLogin("Увійдіть ще раз.");
    }
    if (response.status === 409) {
      const result = await response.json();
      packingFeedback.textContent = result.detail === "PACKING_REVISION_CONFLICT"
        ? "Виміри вже змінилися. Відкрийте пакунки повторно."
        : "Замовлення вже недоступне для підготовки.";
      return;
    }
    if (!response.ok) throw new Error("packing");
    renderPacking(await response.json());
    packingFeedback.textContent = "Виміри збережено.";
  } catch {
    packingFeedback.textContent = "Не вдалося зберегти виміри. Спробуйте ще раз.";
  } finally {
    savingPacking = false;
    for (const element of packingForm.elements) element.disabled = false;
  }
});

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = loginForm.querySelector("button");
  button.disabled = true;
  feedback.textContent = "Входимо до кабінету…";
  try {
    const response = await fetch(api + "/auth/login", {
      method: "POST",
      body: new URLSearchParams(new FormData(loginForm)),
    });
    if (!response.ok) {
      feedback.textContent = response.status === 400 ? "Перевірте логін і пароль або доступ магазину." : "Не вдалося увійти.";
      return;
    }
    loginForm.reset();
    await loadOrders();
  } catch {
    feedback.textContent = "Не вдалося з’єднатися з кабінетом. Спробуйте ще раз.";
  } finally {
    button.disabled = false;
  }
});

logout.addEventListener("click", async () => {
  logout.disabled = true;
  try {
    const response = await fetch(api + "/auth/logout", { method: "POST" });
    if (!response.ok && response.status !== 401) throw new Error("logout");
    showLogin("Ви вийшли з кабінету.");
  } catch {
    feedback.textContent = "Не вдалося вийти. Спробуйте ще раз.";
  } finally {
    logout.disabled = false;
  }
});

refresh.addEventListener("click", () => loadOrders());
for (const choice of queueChoices) {
  choice.addEventListener("click", () => setQueue(choice.dataset.queue));
}
more.addEventListener("click", () => {
  if (nextOffset !== null) loadOrders(nextOffset);
});
loadOrders();
