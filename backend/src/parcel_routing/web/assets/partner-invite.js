const form = document.querySelector("#invite-form");
const feedback = document.querySelector("#invite-feedback");
const signIn = document.querySelector("#invite-sign-in");
const token = window.location.hash.slice(1);
const invalid = "Запрошення недійсне або прострочене. Попросіть оператора надіслати нове.";

const errorMessages = {
  INVALID_INVITE_PASSWORD: "Пароль має містити від 12 до 128 символів.",
  OWNER_LOGIN_UNAVAILABLE: "Для цього email уже є обліковий запис. Зверніться до оператора.",
};

if (/^[\w-]{43}$/.test(token)) form.hidden = false;
else feedback.textContent = invalid;

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector("button");
  button.disabled = true;
  feedback.textContent = "";

  try {
    const response = await fetch("/api/v1/partner-applications/accept-invite", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, password: new FormData(form).get("password") }),
    });

    if (response.ok || response.status === 410) {
      history.replaceState(null, "", window.location.pathname);
      form.reset();
      form.hidden = true;
      if (response.ok) {
        feedback.textContent = "Кабінет активовано. Увійдіть із email із заявки та новим паролем.";
        signIn.hidden = false;
      } else {
        feedback.textContent = invalid;
      }
      return;
    }

    const result = await response.json();
    feedback.textContent = errorMessages[result.detail]
      || "Не вдалося активувати кабінет. Спробуйте ще раз.";
  } catch {
    feedback.textContent = "Не вдалося з’єднатися із сервісом. Спробуйте ще раз.";
  } finally {
    button.disabled = false;
  }
});
