import { createBatchesView } from "./cabinet-batches.js";
import { createOrderBoard } from "./cabinet-board.js";
import { attachPlanning } from "./cabinet-planning.js";
import { action, element, errorMessage, secretField } from "./cabinet-shared.js";

const api = "/api/v1/cabinet";
const feedback = document.querySelector("#cabinet-feedback");
const loginPanel = document.querySelector("#login-panel");
const workspace = document.querySelector("#cabinet-workspace");
const loginForm = document.querySelector("#login-form");
const logout = document.querySelector("#logout");
const refresh = document.querySelector("#refresh-orders");
const orderSearch = document.querySelector("#order-search");
const packingDialog = document.querySelector("#packing-dialog");
const packingForm = document.querySelector("#packing-form");
const packingTitle = document.querySelector("#packing-title");
const packingBoxes = document.querySelector("#packing-boxes");
const packingFeedback = document.querySelector("#packing-feedback");
const addParcel = document.querySelector("#add-parcel");
const closePacking = document.querySelector("#close-packing");
const integrationDialog = document.querySelector("#integration-dialog");
const integrationContent = document.querySelector("#integration-content");
const integrationRefresh = document.querySelector("#refresh-integration");
const contactDialog = document.querySelector("#contact-dialog");
const sentDialog = document.querySelector("#sent-dialog");
const trialDialog = document.querySelector("#trial-dialog");
const fields = [
  { name: "weight_g", label: "Вага, кг", scale: 1000 },
  { name: "length_mm", label: "Довжина, см", scale: 10 },
  { name: "width_mm", label: "Ширина, см", scale: 10 },
  { name: "height_mm", label: "Висота, см", scale: 10 },
];
const board = createOrderBoard({
  request, openPacking: openOrderPacking, showContact, compare: (order) => batches.compare(order),
});
const batches = createBatchesView({
  request, showContact, attachPlanning, refreshOrderQueue,
  onSnapshot: board.setBatch, onPlan: board.setPlan, onPlanError: board.setPlanError,
});
let session = new AbortController();
let openingPacking = false;
let loggingOut = false;
let packingOrder = null;
let packingTrigger = null;
let packingRevision = null;
let savingPacking = false;

function showLogin(message = "") {
  const dialogs = [packingDialog, contactDialog, sentDialog, integrationDialog, trialDialog, document.querySelector("#batch-dialog")];
  const focusLogin = workspace.contains(document.activeElement) || document.activeElement === logout || dialogs.some((dialog) => dialog.open);
  session.abort();
  session = new AbortController();
  feedback.textContent = message;
  loginPanel.hidden = false;
  workspace.hidden = true;
  logout.hidden = true;
  for (const dialog of dialogs) if (dialog.open) dialog.close();
  packingOrder = null;
  packingBoxes.replaceChildren();
  board.reset();
  batches.reset();
  integrationContent.replaceChildren();
  if (focusLogin) loginForm.elements.username.focus();
}

async function loadCabinet() {
  const signal = session.signal;
  try {
    const page = await request("/orders?state=accepted&limit=20&offset=0");
    const focusWorkspace = loginPanel.contains(document.activeElement);
    workspace.hidden = false;
    loginPanel.hidden = true;
    logout.hidden = false;
    feedback.textContent = "";
    board.seed(page);
    void batches.load();
    if (focusWorkspace) document.querySelector("#accepted-panel").focus();
  } catch (error) {
    if (signal.aborted) return;
    loginPanel.hidden = false;
    feedback.textContent = errorMessage(error, "Не вдалося відкрити кабінет. Спробуйте ще раз.");
  }
}

function refreshOrderQueue() {
  if (workspace.hidden) return Promise.resolve();
  return Promise.all([board.load("accepted", { showProgress: false }), board.load("preparing", { showProgress: false })]);
}

async function request(path, method = "GET", body) {
  const options = { method, signal: session.signal };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(api + path, options);
  const payload = response.status === 204 ? null : await response.json();
  options.signal.throwIfAborted();
  if (response.status === 401 || response.status === 403) {
    showLogin(response.status === 401 ? (workspace.hidden ? "" : "Увійдіть ще раз.") : "Доступ до магазину вимкнено.");
    if (response.status === 403) logout.hidden = false;
  }
  if (!response.ok) {
    const error = new Error("Cabinet request failed");
    error.status = response.status;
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
    if (workspace.hidden) return;
    const target = trialDialog.open ? document.querySelector("#trial-status")
      : document.querySelector("#batch-dialog").open ? document.querySelector("#batches-feedback") : feedback;
    target.textContent = errorMessage(error, "Не вдалося завантажити контакт.");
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
    button.disabled = integrationRefresh.disabled = true;
    message.textContent = "";
    try {
      const result = await request("/integration/key", "POST", {replace: integration.has_key});
      if (!controls.isConnected) return;
      controls.replaceChildren(
        element("p", "Ключ показано один раз. Скопіюйте його й збережіть у налаштуваннях сервера магазину.", "notice"),
        secretField("Приватний API-ключ", result.key),
        action("Приховати ключ", showIntegration),
      );
      controls.querySelector("input").focus({ preventScroll: true });
    } catch (error) {
      message.textContent = error.detail === "SHOP_KEY_STATE_CHANGED"
        ? "Стан ключа змінився. Оновіть стан інтеграції."
        : "Не вдалося створити ключ. Оновіть стан інтеграції перед повтором.";
    } finally {
      button.disabled = integrationRefresh.disabled = false;
    }
  });
  controls.append(status, button, message);
  return controls;
}

async function showIntegration() {
  const content = integrationContent;
  const loading = element("p", "Завантажуємо налаштування…", "notice");
  integrationRefresh.disabled = true;
  content.replaceChildren(loading);
  try {
    const integration = await request("/integration");
    if (!loading.isConnected) return;
    const routing = new URL(integration.widget_url);
    const documentation = element("a", "Відкрити партнерський довідник");
    documentation.href = "/docs/partner-api.html";
    const receiver = integration.allowed_origin || "Очікує налаштування";
    const embed = '<iframe src="' + routing.href + '" title="Вибір пункту доставки"></iframe>';
    const settings = element("dl", "", "integration-meta");
    settings.append(element("dt", "Ідентифікатор магазину"), element("dd", integration.shop_id),
      element("dt", "Дозволений origin"), element("dd", receiver));
    const examples = element("details", "", "integration-examples");
    const orderExample = 'POST ' + routing.origin + '/api/v1/orders\n' + JSON.stringify({
      delivery_id: "ідентифікатор з віджета",
      external_order_id: "DEMO-1042",
      delivery_payer: "CUSTOMER",
      allow_alternatives: false,
      contact: { name: "Тестовий покупець", phone: "+380000000001" },
    }, null, 2);
    examples.append(element("summary", "Приклади запитів"), element("pre", orderExample),
      element("pre", 'POST ' + routing.origin + '/api/v1/orders/cancellations\n{"external_order_id":"DEMO-1042"}'),
      element("p", "Передайте покупку після оформлення. Для повтору використайте той самий номер і ті самі початкові дані. Скасування передавайте за номером магазину."));
    content.replaceChildren(
      element("h3", "Віджет оформлення"), settings,
      secretField("HTML-код віджета", embed),
      element("p", "Перевіряйте джерело iframe та origin " + routing.origin + ". Подія delivery.selected містить delivery_id, чинний 30 хвилин.", "muted"),
      element("h3", "Партнерський API"),
      integrationKeyControls(integration),
      element("p", "Приватний ключ інтеграції додавайте в Authorization: Bearer <shop-key> у серверних запитах."),
      examples, documentation,
    );
  } catch (error) {
    if (loading.isConnected) content.replaceChildren(element("p", errorMessage(error, "Не вдалося завантажити інтеграцію."), "notice"));
  } finally {
    integrationRefresh.disabled = false;
  }
}

integrationRefresh.addEventListener("click", showIntegration);
document.querySelector("#integration-tools").addEventListener("click", () => {
  integrationDialog.showModal();
  void showIntegration();
});
integrationDialog.addEventListener("close", () => {
  if (!integrationDialog.open) integrationContent.replaceChildren();
});
document.querySelector("#sent-tools").addEventListener("click", () => {
  sentDialog.showModal();
  void board.load("sent");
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

async function openOrderPacking(order, stage, button) {
  if (openingPacking || loggingOut) return;
  openingPacking = true;
  const signal = session.signal;
  button.disabled = true;

  const starting = stage === "accepted";
  const orderPath = "/orders/" + order.order_id;
  try {
    const snapshot = await request(orderPath + (starting ? "/preparation" : "/parcels"), starting ? "POST" : "GET");
    packingOrder = order;
    packingTrigger = button;
    packingTitle.textContent = "Пакунки · " + order.external_order_id;
    packingFeedback.textContent = "";
    renderPacking(snapshot);
    packingDialog.showModal();
    if (starting) void refreshOrderQueue();
  } catch {
    if (!signal.aborted) feedback.textContent = "Не вдалося відкрити підготовку. Оновіть дошку замовлень.";
  } finally {
    openingPacking = false;
    button.disabled = false;

  }
}

addParcel.addEventListener("click", () => appendBox());
closePacking.addEventListener("click", () => packingDialog.close());
packingDialog.addEventListener("cancel", (event) => {
  if (savingPacking) event.preventDefault();
});
packingDialog.addEventListener("close", () => {
  if (!workspace.hidden) {
    const target = packingTrigger?.isConnected ? packingTrigger : orderSearch;
    target.focus({ preventScroll: true });
  }
  packingTrigger = null;
  packingOrder = null;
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
  const signal = session.signal;
  for (const element of packingForm.elements) element.disabled = true;
  packingFeedback.textContent = "Зберігаємо виміри…";
  try {
    const snapshot = await request("/orders/" + packingOrder.order_id + "/parcels", "PUT", {
      packing_revision: packingRevision, parcels,
    });
    renderPacking(snapshot);
    packingFeedback.textContent = "Виміри збережено.";
    void board.load("preparing", { showProgress: false });
  } catch (error) {
    if (signal.aborted) return;
    if (error.status !== 409) {
      packingFeedback.textContent = "Не вдалося зберегти виміри. Спробуйте ще раз.";
    } else {
      packingFeedback.textContent = error.detail === "PACKING_REVISION_CONFLICT"
        ? "Виміри вже змінилися. Відкрийте пакунки повторно."
        : "Замовлення вже недоступне для підготовки.";
    }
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
    await loadCabinet();
  } catch {
    feedback.textContent = "Не вдалося з’єднатися з кабінетом. Спробуйте ще раз.";
  } finally {
    button.disabled = false;
  }
});

logout.addEventListener("click", async () => {
  loggingOut = true;
  logout.disabled = true;

  try {
    const response = await fetch(api + "/auth/logout", { method: "POST" });
    if (!response.ok && response.status !== 401) throw new Error("logout");
    showLogin("Ви вийшли з кабінету.");
  } catch {
    feedback.textContent = "Не вдалося вийти. Спробуйте ще раз.";
  } finally {
    loggingOut = false;
    logout.disabled = false;

  }
});

refresh.addEventListener("click", async () => {
  refresh.disabled = true;
  feedback.textContent = "";
  try {
    await Promise.all([refreshOrderQueue(), batches.load()]);
  } finally {
    refresh.disabled = false;
  }
});
void loadCabinet();
