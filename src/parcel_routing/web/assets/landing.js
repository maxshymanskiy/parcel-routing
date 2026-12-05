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
