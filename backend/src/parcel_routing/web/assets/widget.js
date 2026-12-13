"use strict";

const widget = document.querySelector("#pickup-widget");
const searchForm = document.querySelector("#point-search");
const query = document.querySelector("#query");
const carrierFilter = document.querySelector("#carrier");
const typeFilter = document.querySelector("#point-type");
const pointList = document.querySelector("#point-list");
const status = document.querySelector("#point-status");
const more = document.querySelector("#more-points");

const carriers = {
  novaposhta: "Нова пошта",
  meest: "Meest",
  ukrposhta: "Укрпошта",
};

const preview = widget.dataset.mode === "preview";
const parentOrigin = preview ? location.origin : widget.dataset.origin;

let filters;
let nextOffset = null;
let request = null;
let saving = false;
let selectedId = null;
let searchTimer;

function applyAppearance() {
  const params = new URLSearchParams(location.search);
  const root = document.documentElement;

  root.dataset.theme = params.get("theme") === "dark" ? "dark" : "light";

  const radius = params.get("radius");
  if (/^\d{1,2}$/.test(radius) && Number(radius) <= 24) {
    root.style.setProperty("--widget-radius", radius + "px");
  }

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

function notifyParent(message) {
  if (window.parent !== window && parentOrigin) {
    window.parent.postMessage(message, parentOrigin);
  }
}

function reportHeight() {
  notifyParent({
    type: "delivery.resize",
    height: Math.ceil(document.documentElement.getBoundingClientRect().height),
  });
}

function showStatus(message, state = "") {
  status.textContent = message;
  status.dataset.state = state;
}

function updateSelection(row, selected) {
  const button = row.querySelector("button");
  button.textContent = selected ? "Обрано" : "Обрати";
  button.setAttribute("aria-pressed", String(selected));
  row.toggleAttribute("data-selected", selected);
}

function pointCard(point) {
  const row = document.createElement("li");
  row.dataset.point = point.id;

  const info = document.createElement("div");
  info.className = "point-info";

  const brand = document.createElement("div");
  brand.className = "point-brand";

  const title = document.createElement("strong");
  const kind = point.point_type === "locker" ? "Поштомат" : "Відділення";
  const carrier = Object.hasOwn(carriers, point.carrier_code)
    ? carriers[point.carrier_code]
    : null;

  if (carrier) {
    const logo = document.createElement("img");
    logo.className = "carrier-logo";
    logo.src = "/assets/carrier-" + point.carrier_code + ".svg";
    logo.alt = carrier;
    brand.append(logo);
  }

  title.textContent = [
    !carrier && point.carrier_code,
    kind,
    point.number && "№" + point.number,
  ].filter(Boolean).join(" · ");
  brand.append(title);

  const address = document.createElement("p");
  address.textContent = point.address || "Адреса не вказана";

  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute(
    "aria-description",
    [carrier || point.carrier_code, kind, point.number, point.address].filter(Boolean).join(" · "),
  );
  button.addEventListener("click", () => selectPoint(point, row));

  // The whole card is a touch target; the button keeps keyboard and screen reader access.
  row.addEventListener("click", (event) => {
    if (!event.target.closest("button") && !getSelection().toString()) button.click();
  });

  info.append(brand, address);
  row.append(info, button);
  updateSelection(row, point.id === selectedId);
  return row;
}

function setBusy(busy) {
  pointList.toggleAttribute("aria-busy", busy);
  more.disabled = busy;
}

async function loadPoints(offset) {
  request?.abort();
  const controller = request = new AbortController();
  const restoreFocus = document.activeElement === more;
  setBusy(true);

  // Keep the current list in place while refining a search, so the widget height stays stable.
  if (offset === 0 && pointList.children.length === 0) showStatus("Шукаємо пункти…");

  try {
    const params = new URLSearchParams(filters);
    params.set("offset", offset);

    const response = await fetch("/api/v1/pickup-points?" + params, { signal: controller.signal });
    if (!response.ok) throw new Error("catalog");

    const page = await response.json();
    const items = page.items.map(pointCard);
    if (offset === 0) pointList.replaceChildren();
    pointList.append(...items);

    nextOffset = page.next_offset;
    more.hidden = nextOffset === null;

    if (pointList.children.length === 0) {
      showStatus("За цим запитом пунктів не знайдено. Змініть адресу або фільтри.");
    } else {
      showStatus(selectedId ? "Пункт отримання обрано." : "", selectedId ? "success" : "");
    }

    if (restoreFocus && more.hidden) {
      (items[0]?.querySelector("button") || query).focus();
    }
  } catch (error) {
    if (controller.signal.aborted) return;
    showStatus("Не вдалося завантажити пункти. Перевірте з’єднання й повторіть пошук.", "error");
  } finally {
    if (request === controller) {
      request = null;
      setBusy(false);
    }
  }
}

async function selectPoint(point, row) {
  if (saving || point.id === selectedId) return;

  saving = true;
  row.setAttribute("data-saving", "");
  showStatus("Зберігаємо вибір…");

  try {
    let message;
    if (preview) {
      message = { type: "delivery.preview", point_id: point.id };
    } else {
      const response = await fetch("/api/v1/delivery-selections", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shop_id: widget.dataset.shop, pickup_point_id: point.id }),
      });
      if (!response.ok) throw new Error("selection");

      const draft = await response.json();
      message = { type: "delivery.selected", delivery_id: draft.delivery_id };
    }

    selectedId = point.id;
    for (const item of pointList.children) {
      updateSelection(item, item.dataset.point === selectedId);
    }
    showStatus(point.address ? "Обрано: " + point.address : "Пункт отримання обрано.", "success");
    navigator.vibrate?.(10);
    notifyParent(message);
  } catch {
    showStatus("Цей вибір не збережено. Оберіть доступний пункт і повторіть.", "error");
  } finally {
    saving = false;
    row.removeAttribute("data-saving");
  }
}

function search() {
  clearTimeout(searchTimer);
  nextOffset = null;
  more.hidden = true;

  filters = new URLSearchParams({ city_katottg: widget.dataset.city, limit: "5" });
  const values = {
    q: query.value.trim(),
    carrier_code: carrierFilter.value,
    point_type: typeFilter.value,
  };
  for (const [key, value] of Object.entries(values)) {
    if (value) filters.set(key, value);
  }

  void loadPoints(0);
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  search();
  query.blur();
});

query.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(search, 350);
});

carrierFilter.addEventListener("change", search);
typeFilter.addEventListener("change", search);

more.addEventListener("click", () => {
  if (nextOffset !== null) void loadPoints(nextOffset);
});

applyAppearance();
new ResizeObserver(reportHeight).observe(document.documentElement);

if (preview) {
  // The preview has a fixed height, so the next page loads when the list is scrolled to its end.
  const scroller = document.querySelector(".point-scroll");

  new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting) && nextOffset !== null && !request) {
        void loadPoints(nextOffset);
      }
    },
    { root: scroller, rootMargin: "0px 0px 120px 0px" },
  ).observe(more);

  const updateFade = () => scroller.toggleAttribute(
    "data-more-below",
    scroller.scrollTop + scroller.clientHeight < scroller.scrollHeight - 4,
  );
  scroller.addEventListener("scroll", updateFade, { passive: true });
  new ResizeObserver(updateFade).observe(pointList);
}

search();
