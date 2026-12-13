import { element, secretField } from "./dom.js";

const api = "/api/v1/cabinet";
const applicationsApi = api + "/service/partner-applications";

const login = document.querySelector("#service-login");
const loginForm = document.querySelector("#service-login-form");
const logout = document.querySelector("#service-logout");
const feedback = document.querySelector("#service-feedback");
const applications = document.querySelector("#service-applications");
const list = document.querySelector("#service-list");
const refresh = document.querySelector("#service-refresh");
const more = document.querySelector("#service-more");

const dateFormat = new Intl.DateTimeFormat("uk-UA", { dateStyle: "medium", timeStyle: "short" });

const statuses = {
  pending: "Очікує розгляду",
  invited: "Запрошення створено",
  active: "Підключено",
};

const reviewErrors = {
  APPLICATION_STATE_CHANGED: "Заявку вже опрацювали. Оновіть список.",
  OWNER_LOGIN_UNAVAILABLE: "Цей email уже належить обліковому запису.",
};

let nextOffset = null;
let loading = false;

function showLogin(message = "", signedIn = false) {
  feedback.textContent = message;
  login.hidden = signedIn;
  logout.hidden = !signedIn;
  applications.hidden = true;
  list.replaceChildren();
}

function inviteDetails(invite, email) {
  const url = new URL("/invite", window.location.origin);
  url.hash = invite.token;
  const deadline = dateFormat.format(new Date(invite.expires_at));

  const mail = element("a", "Відкрити чернетку листа");
  const subject = "Запрошення до Parcel Routing";
  const body = "Вітаємо! Задайте пароль для кабінету вашого магазину за посиланням:\n"
    + url.href
    + "\n\nЗапрошення одноразове й діє до " + deadline + ".";
  mail.href = "mailto:" + encodeURIComponent(email)
    + "?subject=" + encodeURIComponent(subject)
    + "&body=" + encodeURIComponent(body);

  const details = element("div", "", "form-stack");
  details.append(
    element(
      "p",
      "Запрошення діє до " + deadline
        + ". Скопіюйте посилання або надішліть підготовлений лист контактній особі.",
      "notice",
    ),
    secretField("Одноразове посилання", url.href),
    mail,
  );
  return details;
}

function applicationCard(item) {
  const card = element("article", "", "checkout-card");

  const header = element("div", "", "section-header");
  header.append(element("h2", item.shop_name), element("strong", statuses[item.status]));

  const metadata = element("dl", "", "application-meta");
  const rows = [
    ["Сайт", item.website_url],
    ["Контакт", item.email],
    ["Подано", dateFormat.format(new Date(item.created_at))],
  ];
  if (item.invite_expires_at) {
    rows.push(["Запрошення діє до", dateFormat.format(new Date(item.invite_expires_at))]);
  }
  if (item.checkout_origin && item.status === "active") {
    rows.push(["Origin оформлення", item.checkout_origin]);
  }
  if (item.comment) rows.push(["Коментар", item.comment]);

  for (const [label, value] of rows) {
    const row = element("div");
    row.append(element("dt", label), element("dd", value));
    metadata.append(row);
  }

  card.append(header, metadata);
  if (item.status === "active") return card;

  const form = element("form", "", "form-stack");
  form.method = "post";

  const originLabel = element("label", "Origin сторінки оформлення");
  const origin = element("input");
  origin.type = "url";
  origin.value = item.checkout_origin || new URL(item.website_url).origin;
  origin.maxLength = 2083;
  origin.required = true;
  originLabel.append(origin);

  const resend = item.status === "invited";
  const submit = element(
    "button",
    resend ? "Створити нове запрошення" : "Погодити й створити запрошення",
  );
  const hint = resend
    ? "Нове запрошення відкличе попереднє."
    : "Укажіть адресу сайту оформлення без шляху, наприклад https://checkout.example.com.";
  const message = element("p", "", "notice");
  message.setAttribute("role", "status");
  form.append(originLabel, element("p", hint, "muted"), submit, message);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submit.disabled = true;
    message.textContent = "";
    try {
      const response = await fetch(applicationsApi + "/" + item.id + "/invite", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ checkout_origin: origin.value, resend }),
      });
      if (response.status === 401) {
        return showLogin("Увійдіть знову, щоб продовжити.");
      }
      if (response.status === 403) {
        return showLogin("Цей розділ доступний лише операторам сервісу.", true);
      }
      if (response.status === 422) {
        message.textContent = "Укажіть origin у форматі https://checkout.example.com.";
        return;
      }

      const result = await response.json();
      if (!response.ok) {
        message.textContent = reviewErrors[result.detail] || "Не вдалося створити запрошення.";
        return;
      }

      header.lastElementChild.textContent = statuses.invited;
      form.replaceWith(inviteDetails(result, item.email));
    } catch {
      message.textContent = "Не вдалося з’єднатися із сервісом. Оновіть список перед повтором.";
    } finally {
      submit.disabled = false;
    }
  });

  card.append(form);
  return card;
}

async function loadApplications(offset = 0) {
  if (loading) return;
  loading = true;
  refresh.disabled = more.disabled = logout.disabled = true;
  feedback.textContent = "Завантажуємо заявки…";

  try {
    const response = await fetch(applicationsApi + "?offset=" + offset);
    if (response.status === 401) return showLogin();
    if (response.status === 403) {
      return showLogin("Цей розділ доступний лише операторам сервісу.", true);
    }
    if (!response.ok) throw new Error();

    const page = await response.json();
    const cards = page.items.map(applicationCard);
    if (offset === 0) list.replaceChildren(...cards);
    else list.append(...cards);

    nextOffset = page.next_offset;
    more.hidden = nextOffset === null;
    login.hidden = true;
    logout.hidden = applications.hidden = false;
    feedback.textContent = list.children.length ? "" : "Заявок поки немає.";
  } catch {
    login.hidden = !logout.hidden;
    feedback.textContent = "Не вдалося завантажити заявки.";
  } finally {
    loading = refresh.disabled = more.disabled = logout.disabled = false;
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = loginForm.querySelector("button");
  button.disabled = true;
  try {
    const response = await fetch(api + "/auth/login", {
      method: "POST",
      body: new URLSearchParams(new FormData(loginForm)),
    });
    if (!response.ok) return showLogin("Перевірте логін і пароль.");

    loginForm.reset();
    await loadApplications();
  } catch {
    feedback.textContent = "Не вдалося увійти. Спробуйте ще раз.";
  } finally {
    button.disabled = false;
  }
});

logout.addEventListener("click", async () => {
  logout.disabled = true;
  try {
    const response = await fetch(api + "/auth/logout", { method: "POST" });
    if (!response.ok && response.status !== 401) throw new Error();
    showLogin();
  } catch {
    feedback.textContent = "Не вдалося вийти. Спробуйте ще раз.";
  } finally {
    logout.disabled = false;
  }
});

refresh.addEventListener("click", () => void loadApplications());
more.addEventListener("click", () => void loadApplications(nextOffset));

void loadApplications();
