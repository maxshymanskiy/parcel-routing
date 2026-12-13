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
      headers: { "Content-Type": "application/json" },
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

const preview = document.querySelector("#widget-preview");
const previewResult = document.querySelector("#preview-result");
const appearance = { theme: "light", accent: "" };

window.addEventListener("message", (event) => {
  if (event.source !== preview.contentWindow || event.origin !== location.origin) return;
  const message = event.data;
  if (message?.type === "delivery.preview") {
    previewResult.textContent = "Сторінка отримала подію вибору. У магазині вона містить delivery_id.";
  }
});

for (const button of document.querySelectorAll(".appearance button")) {
  button.addEventListener("click", () => {
    const key = "theme" in button.dataset ? "theme" : "accent";
    appearance[key] = button.dataset[key];
    for (const other of document.querySelectorAll(`.appearance [data-${key}]`)) {
      other.setAttribute("aria-pressed", String(other === button));
    }
    const url = new URL(preview.src);
    for (const [name, value] of Object.entries(appearance)) {
      if (value && value !== "light") url.searchParams.set(name, value);
      else url.searchParams.delete(name);
    }
    preview.src = url.href;
    previewResult.textContent = "Рівне · вибір у демонстрації не зберігається.";
  });
}
