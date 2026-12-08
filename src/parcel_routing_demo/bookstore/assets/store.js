"use strict";

const books = [
  { title: "Лісова пісня", author: "Леся Українка", price: 280, cover: "green" },
  { title: "Місто", author: "Валер’ян Підмогильний", price: 320, cover: "blue" },
  { title: "Тіні забутих предків", author: "Михайло Коцюбинський", price: 260, cover: "plum" },
  { title: "Тигролови", author: "Іван Багряний", price: 350, cover: "amber" },
  { title: "Кайдашева сім’я", author: "Іван Нечуй-Левицький", price: 245, cover: "rust" },
  { title: "Захар Беркут", author: "Іван Франко", price: 290, cover: "blue" },
  { title: "Маруся Чурай", author: "Ліна Костенко", price: 380, cover: "plum" },
  { title: "Земля", author: "Ольга Кобилянська", price: 310, cover: "green" },
  { title: "Енеїда", author: "Іван Котляревський", price: 330, cover: "rust" },
  { title: "Кобзар", author: "Тарас Шевченко", price: 360, cover: "amber" },
];

const catalog = document.querySelector("#books");
const cart = new Map();
const cartItems = document.querySelector("#cart-items");
const form = document.querySelector("#checkout-form");
const iframe = document.querySelector("#delivery-widget");
const place = document.querySelector("#place-order");
const cancel = document.querySelector("#cancel-order");
const feedback = document.querySelector("#checkout-feedback");
const deliveryStatus = document.querySelector("#delivery-status");
const checkoutFields = form.querySelectorAll("input, select");
const amount = new Intl.NumberFormat("uk-UA");
const uuidPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
let deliveryId = null;
let pending = null;
let sending = false;
let lastOrder = sessionStorage.getItem("paliturka.lastOrder");
const lastCancelled = sessionStorage.getItem("paliturka.lastCancelled");
if (lastOrder) {
  cancel.hidden = false;
  feedback.textContent = "Замовлення " + lastOrder + " прийнято.";
} else if (lastCancelled) {
  feedback.textContent = "Замовлення " + lastCancelled + " скасовано.";
}

function changeCart(index, difference) {
  if (pending || sending) return;
  const quantity = (cart.get(index) || 0) + difference;
  if (quantity === 0) cart.delete(index);
  else cart.set(index, quantity);
  renderCart();
}

function renderCart() {
  let count = 0;
  let total = 0;
  cartItems.replaceChildren();
  for (const [index, quantity] of cart) {
    const book = books[index];
    count += quantity;
    total += quantity * book.price;
    const row = document.createElement("li");
    const name = document.createElement("span");
    name.textContent = book.title + " × " + quantity;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "text-button";
    remove.textContent = "Прибрати";
    remove.setAttribute("aria-label", "Прибрати одну книжку «" + book.title + "»");
    remove.addEventListener("click", () => changeCart(index, -1));
    row.append(name, remove);
    cartItems.append(row);
  }
  document.querySelector("#cart-count").textContent = count;
  document.querySelector("#cart-total").textContent = amount.format(total) + " грн";
  document.querySelector("#cart-empty").hidden = count !== 0;
  form.hidden = count === 0;
  if (count && !iframe.getAttribute("src")) iframe.src = iframe.dataset.url;
  for (const field of checkoutFields) field.disabled = pending !== null;
  for (const button of document.querySelectorAll("#books button, #cart-items button")) {
    button.disabled = pending !== null || sending;
  }
  place.disabled = !deliveryId || sending;
  place.textContent = pending ? "Повторити надсилання" : "Оформити демо-замовлення";
}

for (const [index, book] of books.entries()) {
  const card = document.createElement("article");
  const cover = document.createElement("div");
  cover.className = "book-cover cover-" + book.cover;
  cover.setAttribute("aria-hidden", "true");
  cover.textContent = book.title;
  const title = document.createElement("h2");
  title.textContent = book.title;
  const author = document.createElement("p");
  author.textContent = book.author;
  const price = document.createElement("strong");
  price.textContent = amount.format(book.price) + " грн";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary";
  button.textContent = "Додати";
  button.setAttribute("aria-label", "Додати «" + book.title + "»");
  button.addEventListener("click", () => changeCart(index, 1));
  card.append(cover, title, author, price, button);
  catalog.append(card);
}

window.addEventListener("message", (event) => {
  if (event.source !== iframe.contentWindow || event.origin !== iframe.dataset.origin) return;
  if (event.data?.type === "delivery.resize" && Number.isFinite(event.data.height)) {
    iframe.style.height = Math.min(Math.max(event.data.height, 260), 900) + "px";
    return;
  }
  if (pending) return;
  const selected = event.data;
  if (!selected || selected.type !== "delivery.selected" ||
      typeof selected.delivery_id !== "string" || !uuidPattern.test(selected.delivery_id)) return;
  deliveryId = selected.delivery_id;
  deliveryStatus.textContent = "Пункт отримання збережено.";
  renderCart();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!deliveryId || cart.size === 0 || sending) return;
  if (!pending) {
    const name = document.querySelector("#buyer-name").value.trim();
    const phone = document.querySelector("#buyer-phone").value.trim();
    if (!name || !phone) {
      feedback.textContent = "Введіть ім’я та телефон.";
      return;
    }
    pending = {
      external_order_id: "DEMO-" + crypto.randomUUID().toUpperCase(),
      delivery_id: deliveryId,
      allow_alternatives: document.querySelector("#allow-alternatives").checked,
      contact: { name, phone },
    };
  }
  sending = true;
  feedback.textContent = "Надсилаємо замовлення…";
  renderCart();
  try {
    const response = await fetch("/checkout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(pending),
    });
    const result = await response.json();
    if (response.status >= 500) throw new Error("retry");
    if (!response.ok) {
      if (result.detail === "DELIVERY_SELECTION_UNAVAILABLE") {
        deliveryId = null;
        deliveryStatus.textContent = "Строк вибору сплив або пункт недоступний. Оберіть пункт знову.";
      }
      pending = null;
      feedback.textContent = "Замовлення не прийнято. Перевірте дані та повторіть.";
      return;
    }
    const reference = pending.external_order_id;
    lastOrder = result.status === "ACCEPTED" ? reference : null;
    if (lastOrder) {
      sessionStorage.setItem("paliturka.lastOrder", lastOrder);
      sessionStorage.removeItem("paliturka.lastCancelled");
    } else {
      sessionStorage.removeItem("paliturka.lastOrder");
      sessionStorage.setItem("paliturka.lastCancelled", reference);
    }
    cancel.hidden = !lastOrder;
    feedback.textContent = result.status === "ACCEPTED"
      ? "Замовлення " + reference + " прийнято."
      : "Замовлення " + reference + " скасовано.";
    pending = deliveryId = null;
    cart.clear();
    form.reset();
    iframe.removeAttribute("src");
    deliveryStatus.textContent = "Оберіть пункт отримання.";
  } catch {
    feedback.textContent = "Відповідь не отримано. Повторіть надсилання того самого замовлення.";
  } finally {
    sending = false;
    renderCart();
  }
});

cancel.addEventListener("click", async () => {
  if (!lastOrder) return;
  cancel.disabled = true;
  try {
    const response = await fetch("/checkout/cancel", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ external_order_id: lastOrder }),
    });
    if (!response.ok) throw new Error("cancel");
    feedback.textContent = "Замовлення " + lastOrder + " скасовано.";
    sessionStorage.setItem("paliturka.lastCancelled", lastOrder);
    lastOrder = null;
    sessionStorage.removeItem("paliturka.lastOrder");
    cancel.hidden = true;
  } catch {
    feedback.textContent = "Не вдалося скасувати замовлення. Спробуйте ще раз.";
  } finally {
    cancel.disabled = false;
  }
});
renderCart();
