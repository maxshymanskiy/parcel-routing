import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef, useState } from "react";
import type { MapPoint } from "../api/types";

const tiles = document.querySelector<HTMLMetaElement>('meta[name="map-tiles"]')?.content;
const tileUrl = tiles && tiles !== "__MAP_TILES__" ? tiles : "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

interface Props {
  points: MapPoint[];
  initialId: string;
  selected: string[];
  onSelect: (id: string) => void;
}

export function PointMap({ points, initialId, selected, onSelect }: Props) {
  const holder = useRef<HTMLDivElement>(null);
  const markers = useRef(new Map<string, L.Marker>());
  const select = useRef(onSelect);
  select.current = onSelect;
  const [notice, setNotice] = useState("");
  const located = points.filter((point) => Number.isFinite(point.latitude) && Number.isFinite(point.longitude));

  useEffect(() => {
    if (!holder.current || !located.length) return;
    const map = L.map(holder.current, { scrollWheelZoom: false, maxZoom: 18 });
    map.attributionControl.setPrefix(false);
    let loaded = false;
    L.tileLayer(tileUrl, {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
      referrerPolicy: "origin",
      maxZoom: 18,
    })
      .on("tileload", () => {
        loaded = true;
        setNotice("");
      })
      .on("tileerror", () => !loaded && setNotice("Фон карти недоступний. Позначки й перелік пунктів залишаються."))
      .addTo(map);
    map.fitBounds(
      located.map((point) => [point.latitude!, point.longitude!] as [number, number]),
      { maxZoom: 16, padding: [28, 28], animate: false },
    );
    for (const point of located) {
      const initial = point.id === initialId;
      const marker = L.marker([point.latitude!, point.longitude!], {
        title: point.address ?? "Пункт отримання",
        icon: L.divIcon({ className: "point-marker" + (initial ? " initial" : ""), iconSize: [24, 24] }),
        zIndexOffset: initial ? 20 : 0,
      })
        .on("click", () => select.current(point.id))
        .addTo(map);
      marker.getElement()?.setAttribute("aria-label", (initial ? "Початковий пункт. " : "Пункт. ") + (point.address ?? point.carrier_code));
      markers.current.set(point.id, marker);
    }
    const observer = new ResizeObserver(() => map.invalidateSize());
    observer.observe(holder.current);
    return () => {
      observer.disconnect();
      markers.current.clear();
      map.remove();
    };
    // Points are fixed for one opened comparison.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [points, initialId]);

  useEffect(() => {
    for (const [id, marker] of markers.current) {
      const active = selected.includes(id);
      marker.getElement()?.classList.toggle("selected", active);
      marker.setZIndexOffset(active ? 100 : id === initialId ? 20 : 0);
    }
  }, [selected, initialId, points]);

  if (!located.length) return <p className="muted small">У каталозі немає координат для цих пунктів.</p>;
  return (
    <div className="map-area">
      <div ref={holder} className="point-map" aria-label="Карта пунктів отримання" />
      <p className="muted small">{notice || "Світла позначка — початковий пункт. Натисніть позначку або виберіть варіант зі списку."}</p>
    </div>
  );
}
