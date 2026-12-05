"use strict";

const widget = document.querySelector("#pickup-widget");
const searchForm = document.querySelector("#point-search");
const pointList = document.querySelector("#point-list");
const status = document.querySelector("#point-status");
const more = document.querySelector("#more-points");
const submitSearch = searchForm.querySelector("button");
const carriers = { novaposhta: "Нова пошта", meest: "Meest", ukrposhta: "Укрпошта" };
let filters;
let nextOffset = null;
let loading = false;
let saving = false;
let selectedId = null;

function applyAppearance() {
  const params = new URLSearchParams(location.search);
  const root = document.documentElement;
  root.dataset.theme = params.get("theme") === "dark" ? "dark" : "light";
  const radius = params.get("radius");
  if (/^\d{1,2}$/.test(radius) && Number(radius) <= 24) root.style.setProperty("--widget-radius", radius + "px");
  const font = params.get("font");
  if (font === "system") root.style.setProperty("--widget-font", "system-ui, sans-serif");
  if (font === "serif") root.style.setProperty("--widget-font", "Georgia, serif");

  const accent = params.get("accent");
  if (!/^[0-9a-f]{6}$/i.test(accent)) return;
  const [red, green, blue] = accent.match(/../g).map((pair) => {
    const channel = Number.parseInt(pair, 16) / 255;
    return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4;
  });
  const luminance = .2126 * red + .7152 * green + .0722 * blue;
  root.style.setProperty("--widget-accent", "#" + accent);
  root.style.setProperty("--widget-on-accent", luminance > .179 ? "#000" : "#fff");
}

function showStatus(message, state = "") {
  status.textContent = message;
  status.dataset.state = state;
}

function updateSelection(button, selected) {
  button.textContent = selected ? "Обрано" : "Обрати";
  button.setAttribute("aria-pressed", String(selected));
  button.closest("li").toggleAttribute("data-selected", selected);
}

function pointCard(point) {
  const row = document.createElement("li");
  const info = document.createElement("div");
  info.className = "point-info";
  const brand = document.createElement("div");
  brand.className = "point-brand";
  const title = document.createElement("strong");
  const kind = point.point_type === "locker" ? "Поштомат" : "Відділення";
  const carrier = Object.hasOwn(carriers, point.carrier_code) ? carriers[point.carrier_code] : null;
  if (carrier) {
    const logo = document.createElement("img");
    logo.className = "carrier-logo";
    logo.src = "/assets/carrier-" + point.carrier_code + ".svg";
    logo.alt = carrier;
    brand.append(logo);
  }
  title.textContent = [!carrier && point.carrier_code, kind, point.number].filter(Boolean).join(" · ");
  brand.append(title);
  const address = document.createElement("p");
  address.textContent = point.address || "Адреса не вказана";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary";
  button.dataset.point = point.id;
  button.setAttribute("aria-description", [carrier || point.carrier_code, kind, point.number, point.address].filter(Boolean).join(" · "));
  button.addEventListener("click", () => selectPoint(point));
  info.append(brand, address);
  row.append(info, button);
  updateSelection(button, point.id === selectedId);
  return row;
}

async function loadPoints(offset) {
  if (loading || saving) return;
  loading = true;
  const restoreFocus = document.activeElement === more;
  submitSearch.disabled = true;
  more.disabled = true;
  pointList.setAttribute("aria-busy", "true");
  showStatus("Шукаємо пункти…");
  try {
    const params = new URLSearchParams(filters);
    params.set("offset", offset);
    const response = await fetch("/api/v1/pickup-points?" + params);
    if (!response.ok) throw new Error("catalog");
    const page = await response.json();
    if (offset === 0) pointList.replaceChildren();
    const items = page.items.map(pointCard);
    pointList.append(...items);
    nextOffset = page.next_offset;
    more.hidden = nextOffset === null;
    showStatus(selectedId ? "Пункт отримання обрано." : "", selectedId ? "success" : "");
    if (pointList.children.length === 0) showStatus("За цим запитом пунктів не знайдено.");
    if (restoreFocus && more.hidden && document.activeElement === document.body) {
      (items[0]?.querySelector("button") || document.querySelector("#query")).focus();
    }
  } catch {
    showStatus("Не вдалося завантажити пункти. Спробуйте ще раз.", "error");
  } finally {
    loading = false;
    submitSearch.disabled = false;
    more.disabled = false;
    pointList.removeAttribute("aria-busy");
  }
}

async function selectPoint(point) {
  if (saving || loading) return;
  saving = true;
  const buttons = pointList.querySelectorAll("button");
  for (const button of buttons) button.disabled = true;
  submitSearch.disabled = more.disabled = true;
  showStatus("Зберігаємо вибір…");
  try {
    const response = await fetch("/api/v1/delivery-selections", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ shop_id: widget.dataset.shop, pickup_point_id: point.id }),
    });
    if (!response.ok) throw new Error("selection");
    const draft = await response.json();
    selectedId = point.id;
    for (const button of buttons) updateSelection(button, button.dataset.point === selectedId);
    showStatus(point.address ? "Обрано: " + point.address : "Пункт отримання обрано.", "success");
    window.parent.postMessage({ type: "delivery.selected", delivery_id: draft.delivery_id }, widget.dataset.origin);
  } catch {
    showStatus("Цей вибір не збережено. Оберіть доступний пункт і повторіть.", "error");
  } finally {
    saving = false;
    for (const button of buttons) button.disabled = false;
    submitSearch.disabled = more.disabled = false;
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
  loadPoints(0);
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  search();
});
more.addEventListener("click", () => {
  if (nextOffset !== null) loadPoints(nextOffset);
});
applyAppearance();
search();
