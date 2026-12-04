"use strict";

const widget = document.querySelector("#pickup-widget");
const searchForm = document.querySelector("#point-search");
const pointList = document.querySelector("#point-list");
const status = document.querySelector("#point-status");
const more = document.querySelector("#more-points");
const carriers = { novaposhta: "Нова пошта", meest: "Meest", ukrposhta: "Укрпошта" };
let filters;
let nextOffset = null;
let loading = false;
let saving = false;
let selectedId = null;

function pointCard(point) {
  const row = document.createElement("li");
  const info = document.createElement("div");
  const title = document.createElement("strong");
  const kind = point.point_type === "locker" ? "Поштомат" : "Відділення";
  title.textContent = [carriers[point.carrier_code] || point.carrier_code, kind, point.number].filter(Boolean).join(" · ");
  const address = document.createElement("p");
  address.textContent = point.address || "Адреса не вказана";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary";
  button.dataset.point = point.id;
  button.textContent = point.id === selectedId ? "Обрано" : "Обрати";
  button.setAttribute("aria-pressed", String(point.id === selectedId));
  button.addEventListener("click", () => selectPoint(point));
  info.append(title, address);
  row.append(info, button);
  return row;
}

async function loadPoints(offset) {
  if (loading || saving) return;
  loading = true;
  searchForm.querySelector("button").disabled = true;
  more.disabled = true;
  status.textContent = "Шукаємо пункти…";
  try {
    const params = new URLSearchParams(filters);
    params.set("offset", offset);
    const response = await fetch("/api/v1/pickup-points?" + params);
    if (!response.ok) throw new Error("catalog");
    const page = await response.json();
    if (offset === 0) pointList.replaceChildren();
    pointList.append(...page.items.map(pointCard));
    nextOffset = page.next_offset;
    more.hidden = nextOffset === null;
    status.textContent = selectedId ? "Пункт отримання обрано." : "";
    if (pointList.children.length === 0) status.textContent = "За цим запитом пунктів не знайдено.";
  } catch {
    status.textContent = "Не вдалося завантажити пункти. Спробуйте ще раз.";
  } finally {
    loading = false;
    searchForm.querySelector("button").disabled = false;
    more.disabled = false;
  }
}

async function selectPoint(point) {
  if (saving || loading) return;
  saving = true;
  const buttons = pointList.querySelectorAll("button");
  for (const button of buttons) button.disabled = true;
  status.textContent = "Зберігаємо вибір…";
  try {
    const response = await fetch("/api/v1/delivery-selections", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ shop_id: widget.dataset.shop, pickup_point_id: point.id }),
    });
    if (!response.ok) throw new Error("selection");
    const draft = await response.json();
    selectedId = point.id;
    for (const button of buttons) {
      const selected = button.dataset.point === selectedId;
      button.textContent = selected ? "Обрано" : "Обрати";
      button.setAttribute("aria-pressed", String(selected));
    }
    status.textContent = point.address ? "Обрано: " + point.address : "Пункт отримання обрано.";
    window.parent.postMessage({ type: "delivery.selected", delivery_id: draft.delivery_id }, widget.dataset.origin);
  } catch {
    status.textContent = "Цей вибір не збережено. Оберіть доступний пункт і повторіть.";
  } finally {
    saving = false;
    for (const button of buttons) button.disabled = false;
  }
}

function search() {
  if (loading || saving) return;
  pointList.replaceChildren();
  nextOffset = null;
  more.hidden = true;
  filters = new URLSearchParams({ city_katottg: widget.dataset.city, limit: "4" });
  const values = {
    q: document.querySelector("#query").value.trim(),
    carrier_code: document.querySelector("#carrier").value,
    point_type: document.querySelector("#point-type").value,
  };
  for (const [key, value] of Object.entries(values)) {
    if (value) filters.set(key, value);
  }
  pointList.replaceChildren();
  more.hidden = true;
  loadPoints(0);
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  search();
});
more.addEventListener("click", () => {
  if (nextOffset !== null) loadPoints(nextOffset);
});
search();
