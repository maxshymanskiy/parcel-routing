export function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function action(label, onClick, className = "secondary") {
  const button = element("button", label, className);
  button.type = "button";
  button.addEventListener("click", onClick);
  return button;
}

const errors = {
  CABINET_ACCESS_UNAVAILABLE: "Доступ до магазину вимкнено.",
  BATCH_NOT_FOUND: "Партію не знайдено.",
  BATCH_REVISION_CONFLICT: "Партію змінено в іншому вікні. Оновіть її й повторіть дію.",
  SHIPMENT_SELECTION_UNAVAILABLE: "Поточний склад відправлень змінився. Оновіть партію.",
  ORDER_NOT_READY: "Додайте щонайменше одну коробку та вагу кожної коробки.",
  ORDER_ALREADY_IN_BATCH: "Одне із замовлень уже додано до партії.",
  ORDER_LOCKED: "Зніміть фіксацію маршруту перед поверненням на підготовку.",
  ORDER_ALREADY_HANDED_OVER: "Передане замовлення не можна повернути на підготовку.",
  ORDER_CONTACT_NOT_FOUND: "Контакт для цього замовлення недоступний.",
  ORDER_CONTACT_UNAVAILABLE: "Не вдалося прочитати контакт покупця.",
  PLAN_VERSION_NOT_FOUND: "Версію плану не знайдено.",
  PLAN_CONFLICT: "Дія недоступна для поточного складу й стану партії.",
  INCOMPLETE_PLAN: "Підтвердження потребує призначення для кожної коробки.",
  COVERAGE_ACKNOWLEDGEMENT_REQUIRED: "Підтвердьте, що переглянули попередження щодо тарифів.",
};

export function errorMessage(error, fallback) {
  return errors[error.detail] || fallback;
}

export function checkbox(labelText, value) {
  const label = element("label", "", "check-label");
  const input = element("input");
  input.type = "checkbox";
  input.value = value;
  label.append(input, labelText);
  return label;
}

export function secretField(label, value) {
  const row = element("div", "", "secret-field");
  const input = element("input");
  input.readOnly = true;
  input.value = value;
  input.setAttribute("aria-label", label);
  const copy = action("Копіювати", async () => {
    try {
      await navigator.clipboard.writeText(input.value);
      copy.textContent = "Скопійовано";
    } catch {
      input.focus();
      input.select();
      copy.textContent = "Виділено для копіювання";
    }
  });
  row.append(input, copy);
  return row;
}
