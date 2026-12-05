const form = document.querySelector("#partner-application-form");
const submit = document.querySelector("#submit-application");
const submitLabel = submit.querySelector(".submit-label");
const formError = document.querySelector("#form-error");
const formSuccess = document.querySelector("#form-success");
const applicationReference = document.querySelector("#application-reference");

const hints = {
  shop_name: "Вкажіть назву магазину до 255 символів.",
  website_url: "Вкажіть URL магазину, що починається з https:// або http://.",
  email: "Вкажіть дійсну адресу електронної пошти.",
  comment: "Введіть коментар до 2000 символів.",
};

function showFieldError(name) {
  const field = form.elements.namedItem(name);
  if (!field || !Object.hasOwn(hints, name)) return false;
  field.setAttribute("aria-invalid", "true");
  document.getElementById(field.getAttribute("aria-describedby")).textContent = hints[name];
  return true;
}

function clearFieldError(field) {
  field.removeAttribute("aria-invalid");
  document.getElementById(field.getAttribute("aria-describedby")).textContent = "";
}

function showError(message) {
  formError.textContent = message;
  formError.hidden = false;
  const target = form.querySelector('[aria-invalid="true"]') || formError;
  target.focus();
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submit.disabled) return;

  formError.hidden = formSuccess.hidden = true;
  const data = {};
  for (const name of Object.keys(hints)) {
    const field = form.elements.namedItem(name);
    clearFieldError(field);
    data[name] = field.value.trim();
    if (!field.validity.valid || (field.required && !data[name])) showFieldError(name);
  }
  if (form.querySelector('[aria-invalid="true"]')) {
    showError("Перевірте позначені поля.");
    return;
  }

  submit.disabled = true;
  submit.setAttribute("aria-busy", "true");
  submitLabel.textContent = "Надсилаємо…";
  try {
    data.comment = data.comment || null;
    const response = await fetch(form.action, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(data),
    });
    if (response.status === 422) {
      const result = await response.json();
      const errors = Array.isArray(result.detail) ? result.detail : [];
      for (const error of errors) showFieldError(error.loc?.at(-1));
      showError("Перевірте дані форми.");
      return;
    }
    if (response.status !== 201) {
      showError("Не вдалося надіслати заявку. Спробуйте ще раз.");
      return;
    }

    const receipt = await response.json();
    applicationReference.textContent = "Номер заявки " + receipt.id;
    formSuccess.hidden = false;
    form.reset();
    formSuccess.focus();
  } catch {
    showError("Не вдалося з’єднатися із сервером. Спробуйте ще раз.");
  } finally {
    submit.disabled = false;
    submit.removeAttribute("aria-busy");
    submitLabel.textContent = "Надіслати заявку";
  }
});

form.addEventListener("input", (event) => {
  if (event.target.hasAttribute("aria-invalid")) clearFieldError(event.target);
});

const carrierButtons = document.querySelectorAll("[data-carrier]");
const carrierNames = new Map([...carrierButtons].map((button) => [button.dataset.carrier, button.querySelector("img")?.alt]));
const previewPoints = document.querySelector("#preview-points");
const previewStatus = document.querySelector("#preview-status");
let previewRequest;

async function browsePoints(selected) {
  previewRequest?.abort();
  const { signal } = previewRequest = new AbortController();
  for (const button of carrierButtons) button.setAttribute("aria-pressed", String(button === selected));
  previewPoints.replaceChildren();
  previewPoints.setAttribute("aria-busy", "true");
  previewStatus.textContent = "Завантажуємо пункти…";
  const params = new URLSearchParams({
    city_katottg: "UA56060470010041018",
    limit: "3",
  });
  if (selected.dataset.carrier) params.set("carrier_code", selected.dataset.carrier);
  try {
    const response = await fetch("/api/v1/pickup-points?" + params, { signal });
    if (!response.ok) throw new Error("catalog");
    const { items } = await response.json();
    signal.throwIfAborted();
    for (const point of items) {
      const item = document.createElement("li");
      const name = document.createElement("strong");
      const address = document.createElement("span");
      name.textContent = point.point_type === "locker" ? "Поштомат" : "Відділення";
      if (point.number) name.textContent += " №" + point.number;
      if (!selected.dataset.carrier) name.textContent = (carrierNames.get(point.carrier_code) || point.carrier_code) + " · " + name.textContent;
      address.textContent = point.address || "Адреса не вказана";
      item.append(name, address);
      previewPoints.append(item);
    }
    previewStatus.textContent = items.length ? "" : "Для цього перевізника в каталозі Рівного поки немає пунктів.";
  } catch {
    if (!signal.aborted) previewStatus.textContent = "Каталог тимчасово недоступний. Повторіть вибір перевізника.";
  } finally {
    if (!signal.aborted) previewPoints.removeAttribute("aria-busy");
  }
}

for (const button of carrierButtons) button.addEventListener("click", () => browsePoints(button));
void browsePoints(carrierButtons[0]);
