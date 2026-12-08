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
