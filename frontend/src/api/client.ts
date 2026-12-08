const base = "/api/v1/cabinet";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: unknown,
  ) {
    super(`Cabinet request failed with ${status}`);
  }
}

type Listener = (status: 401 | 403) => void;
const listeners = new Set<Listener>();

export function onAuthError(listener: Listener) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const init: RequestInit = { method };
  if (body instanceof URLSearchParams) {
    init.body = body;
  } else if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  const response = await fetch(base + path, init);
  const payload = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    if ((response.status === 401 || response.status === 403) && !path.startsWith("/auth/")) {
      for (const listener of listeners) listener(response.status);
    }
    throw new ApiError(response.status, payload?.detail);
  }
  return payload as T;
}

const messages: Record<string, string> = {
  CABINET_ACCESS_UNAVAILABLE: "Доступ до магазину вимкнено.",
  BATCH_NOT_FOUND: "Партію не знайдено.",
  BATCH_REVISION_CONFLICT: "Партію щойно змінено. Дані оновлено — повторіть дію.",
  SHIPMENT_SELECTION_UNAVAILABLE: "Склад відправлень змінився. Дані оновлено.",
  ORDER_NOT_READY: "Спершу збережіть щонайменше одну коробку з вагою.",
  ORDER_ALREADY_IN_BATCH: "Замовлення вже в партії.",
  ORDER_LOCKED: "Зніміть фіксацію маршруту, перш ніж повертати замовлення.",
  ORDER_ALREADY_HANDED_OVER: "Передане замовлення не можна повернути на підготовку.",
  ORDER_CONTACT_NOT_FOUND: "Контакт для цього замовлення недоступний.",
  ORDER_CONTACT_UNAVAILABLE: "Не вдалося прочитати контакт покупця.",
  PACKING_REVISION_CONFLICT: "Виміри щойно змінилися. Відкрийте пакування повторно.",
  PLAN_VERSION_NOT_FOUND: "Версію плану не знайдено.",
  PLAN_CONFLICT: "Дія недоступна для поточного складу й стану партії.",
  INCOMPLETE_PLAN: "Для підтвердження кожна коробка потребує призначення.",
  COVERAGE_ACKNOWLEDGEMENT_REQUIRED: "Підтвердьте, що переглянули попередження щодо тарифів.",
  SHOP_KEY_STATE_CHANGED: "Стан ключа змінився. Сторінку оновлено.",
};

export function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && typeof error.detail === "string") {
    return messages[error.detail] ?? fallback;
  }
  return fallback;
}
