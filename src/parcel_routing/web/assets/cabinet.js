"use strict";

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
let nextOffset = null;
let busy = false;

function showLogin(message = "") {
  feedback.textContent = message;
  loginPanel.hidden = false;
  queuePanel.hidden = true;
  logout.hidden = true;
  rows.replaceChildren();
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
  return row;
}

async function loadOrders(offset = 0) {
  if (busy) return;
  busy = true;
  refresh.disabled = more.disabled = logout.disabled = true;
  feedback.textContent = "Завантажуємо замовлення…";
  try {
    const response = await fetch(api + "/orders?limit=20&offset=" + offset);
    if (response.status === 401) return showLogin();
    if (response.status === 403) {
      showLogin("Доступ до магазину вимкнено.");
      logout.hidden = false;
      return;
    }
    if (!response.ok) throw new Error("orders");
    const page = await response.json();
    loginPanel.hidden = true;
    queuePanel.hidden = false;
    logout.hidden = false;
    if (offset === 0) rows.replaceChildren();
    rows.append(...page.items.map(orderRow));
    table.hidden = rows.children.length === 0;
    feedback.textContent = table.hidden ? "Нових замовлень поки немає." : "";
    nextOffset = page.next_offset;
    more.hidden = nextOffset === null;
  } catch {
    feedback.textContent = "Не вдалося завантажити замовлення. Оновіть сторінку або спробуйте ще раз.";
  } finally {
    busy = false;
    refresh.disabled = more.disabled = logout.disabled = false;
  }
}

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
more.addEventListener("click", () => {
  if (nextOffset !== null) loadOrders(nextOffset);
});
loadOrders();
