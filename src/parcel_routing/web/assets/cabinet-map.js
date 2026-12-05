import { element } from "./cabinet-shared.js";

export function mountPointMap(holder, points, initialId, tileUrl, onSelect) {
  const located = points.filter((point) => Number.isFinite(point.latitude) && Number.isFinite(point.longitude));
  const notice = element("p", "", "muted map-notice");
  notice.setAttribute("role", "status");
  if (!located.length || !window.L) {
    notice.textContent = located.length ? "Карта недоступна. Виберіть пункт зі списку." : "У каталозі немає координат для цих пунктів.";
    holder.replaceChildren(notice);
    return null;
  }

  const surface = element("div", "", "point-map");
  surface.setAttribute("aria-label", "Карта пунктів отримання");
  holder.replaceChildren(surface, notice);
  const leaflet = window.L;
  const map = leaflet.map(surface, { scrollWheelZoom: false, maxZoom: 18, attributionControl: Boolean(tileUrl) });
  if (tileUrl) {
    map.attributionControl.setPrefix(false);
    let loaded = false;
    leaflet.tileLayer(tileUrl, {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
      referrerPolicy: "origin",
      maxZoom: 18,
    }).on("tileload", () => {
      loaded = true;
      notice.textContent = "";
    }).on("tileerror", () => {
      if (!loaded) notice.textContent = "Фон карти недоступний. Позначки й перелік пунктів залишаються доступними.";
    }).addTo(map);
  }
  map.fitBounds(located.map((point) => [point.latitude, point.longitude]), {
    maxZoom: 16, padding: [28, 28], animate: false,
  });

  const markers = new Map();
  for (const point of located) {
    const initial = point.id === initialId;
    const marker = leaflet.marker([point.latitude, point.longitude], {
      title: point.address || "Пункт отримання",
      icon: leaflet.divIcon({ className: "point-marker" + (initial ? " initial" : ""), iconSize: [24, 24] }),
      zIndexOffset: initial ? 20 : 0,
    }).on("click", () => onSelect(point.id)).addTo(map);
    marker.getElement().setAttribute("aria-label", (initial ? "Початковий пункт. " : "Пункт. ") + (point.address || point.carrier_code));
    markers.set(point.id, marker);
  }

  return {
    select(ids) {
      for (const [id, marker] of markers) {
        const selected = ids.includes(id);
        marker.getElement().classList.toggle("selected", selected);
        marker.setZIndexOffset(selected ? 100 : id === initialId ? 20 : 0);
      }
    },
    destroy: () => map.remove(),
  };
}
