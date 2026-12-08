import { useSyncExternalStore } from "react";

/** Box sizes a manager reuses while packing; kept in this browser only. */
export interface BoxTemplate {
  id: string;
  name: string;
  length_cm: number;
  width_cm: number;
  height_cm: number;
}

const storageKey = "parcelRouting.boxTemplates";
const defaults: BoxTemplate[] = [
  { id: "s", name: "Мала", length_cm: 24, width_cm: 17, height_cm: 10 },
  { id: "m", name: "Середня", length_cm: 35, width_cm: 25, height_cm: 15 },
  { id: "l", name: "Велика", length_cm: 50, width_cm: 40, height_cm: 30 },
];
const subscribers = new Set<() => void>();
let cache: { raw: string | null; value: BoxTemplate[] } | null = null;

function read(): BoxTemplate[] {
  const raw = localStorage.getItem(storageKey);
  if (cache?.raw === raw) return cache.value;
  let value = defaults;
  try {
    const parsed: unknown = raw ? JSON.parse(raw) : null;
    if (Array.isArray(parsed)) value = parsed.filter((item): item is BoxTemplate => typeof item?.id === "string" && typeof item?.name === "string" && [item.length_cm, item.width_cm, item.height_cm].every((side) => Number.isFinite(side) && side > 0));
  } catch {
    value = defaults;
  }
  cache = { raw, value };
  return value;
}

function write(templates: BoxTemplate[]) {
  localStorage.setItem(storageKey, JSON.stringify(templates));
  subscribers.forEach((notify) => notify());
}

export function useBoxTemplates() {
  const templates = useSyncExternalStore((notify) => {
    subscribers.add(notify);
    window.addEventListener("storage", notify);
    return () => {
      subscribers.delete(notify);
      window.removeEventListener("storage", notify);
    };
  }, read);
  return {
    templates,
    add: (template: Omit<BoxTemplate, "id">) => write([...read(), { ...template, id: Date.now().toString(36) }]),
    remove: (id: string) => write(read().filter((item) => item.id !== id)),
  };
}

export function templateLabel(template: BoxTemplate) {
  return `${template.name} · ${template.length_cm}×${template.width_cm}×${template.height_cm} см`;
}
