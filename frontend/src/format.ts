import type { BatchSummary, Issue, OrderLine, Payer } from "./api/types";

const money = new Intl.NumberFormat("uk-UA", { style: "currency", currency: "UAH" });
const plural = new Intl.PluralRules("uk-UA");
const dateTime = new Intl.DateTimeFormat("uk-UA", {
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

export const carriers: Record<string, string> = {
  novaposhta: "Нова пошта",
  meest: "Meest",
  ukrposhta: "Укрпошта",
};

export const strategies = { MIN_COST: "Найдешевше", FASTEST: "Найшвидше" } as const;

export function amount(kop: number | null | undefined) {
  return kop == null ? "—" : money.format(kop / 100);
}

/** Signed difference where a positive value is a saving. */
export function change(kop: number | null | undefined) {
  if (kop == null) return "—";
  if (kop === 0) return "Без різниці";
  return (kop > 0 ? "−" : "+") + money.format(Math.abs(kop) / 100);
}

export function tone(kop: number | null | undefined) {
  return kop == null || kop === 0 ? "" : kop > 0 ? "good" : "bad";
}

export function count(n: number, forms: [string, string, string]) {
  const index = { one: 0, few: 1, many: 2, other: 2 }[plural.select(n) as "one"] ?? 2;
  return `${n} ${forms[index]}`;
}

export const boxes = (n: number) => count(n, ["коробка", "коробки", "коробок"]);
export const orders = (n: number) => count(n, ["замовлення", "замовлення", "замовлень"]);

export function payer(value: Payer) {
  return value === "STORE" ? "Платить магазин" : "Платить покупець";
}

export function when(iso: string) {
  return dateTime.format(new Date(iso));
}

/** Human batch name: number in creation order and its date instead of a UUID slice. */
export function batchName(batch: Pick<BatchSummary, "id" | "created_at">, list?: BatchSummary[]) {
  const ordered = list ? [...list].sort((a, b) => a.created_at.localeCompare(b.created_at)) : [];
  const index = ordered.findIndex((item) => item.id === batch.id);
  const day = new Intl.DateTimeFormat("uk-UA", { day: "numeric", month: "short" }).format(new Date(batch.created_at));
  return index >= 0 ? `Партія №${index + 1} · ${day}` : `Партія від ${day}`;
}

export function carrier(code: string) {
  return carriers[code] ?? code;
}

export function size(m: { length_mm: number | null; width_mm: number | null; height_mm: number | null }) {
  const sides = [m.length_mm, m.width_mm, m.height_mm];
  return sides.every((side) => side != null) ? sides.map((side) => side! / 10).join(" × ") + " см" : "";
}

export function days(value: number | null) {
  return value == null ? "строк невідомий" : count(value, ["день", "дні", "днів"]);
}

const issueText: Record<string, string> = {
  POINT_MISSING: "Пункт не знайдено",
  POINT_INACTIVE: "Пункт не працює",
  MISSING_COORDINATES: "Бракує координат для пошуку альтернатив",
  MISSING_MEASUREMENTS: "Бракує вимірів коробки",
  UNKNOWN_POINT_LIMIT: "Обмеження пункту неперевірені",
  POINT_LIMIT_EXCEEDED: "Коробка перевищує ліміт пункту",
  NO_TARIFF_DATA: "Бракує тарифних даних оператора",
  NO_SERVICE: "Для пункту бракує налаштованої послуги",
  NO_TARIFF_CATEGORY: "Немає категорії для вимірів коробки",
  NO_TARIFF_PRICE: "Ціну послуги не задано",
  NO_HANDOVER_FEE: "Витрати передачі оператору не задано",
  NO_ALLOWED_ASSIGNMENT: "Бракує допустимого призначення",
  DECISION_REQUIRES_REVIEW: "Умови покупця потребують уточнення",
  NO_COMPARABLE_TIME: "Невідомий порівнюваний строк. Спробуйте «Найдешевше».",
  ALTERNATIVES_NOT_ALLOWED: "Для замовлення недоступні альтернативи",
};
const fieldText: Record<string, string> = { weight_g: "вага", length_mm: "довжина", width_mm: "ширина", height_mm: "висота" };

export function issues(items: Issue[] | undefined) {
  return [
    ...new Set(
      (items ?? []).map((issue) =>
        [issueText[issue.code] ?? issue.code, issue.carrier_code ? carrier(issue.carrier_code) : "", ...(issue.fields ?? []).map((f) => fieldText[f] ?? f)]
          .filter(Boolean)
          .join(" · "),
      ),
    ),
  ];
}

export const units = (n: number) => count(n, ["одиниця", "одиниці", "одиниць"]);

/** Short card line: the first product and how many other lines follow. */
export function linesSummary(lines: OrderLine[] | undefined) {
  if (!lines?.length) return "";
  const [first, ...rest] = lines;
  return `${first.name}${first.quantity > 1 ? ` × ${first.quantity}` : ""}${rest.length ? ` і ще ${count(rest.length, ["позиція", "позиції", "позицій"])}` : ""}`;
}
