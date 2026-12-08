import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { errorMessage, request } from "../api/client";
import { useIntegration } from "../api/queries";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { useToast } from "../ui/Toast";

function Secret({ label, value }: { label: string; value: string }) {
  const notify = useToast();
  return (
    <div className="secret">
      <input readOnly value={value} aria-label={label} onFocus={(event) => event.target.select()} />
      <button
        type="button"
        className="button secondary"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            notify("Скопійовано.", "success");
          } catch {
            notify("Не вдалося скопіювати. Виділіть текст вручну.", "error");
          }
        }}
      >
        <Icon name="copy" /> Копіювати
      </button>
    </div>
  );
}

export function IntegrationPage() {
  const integration = useIntegration();
  const client = useQueryClient();
  const [key, setKey] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function issue(replace: boolean) {
    setBusy(true);
    setError("");
    try {
      setKey((await request<{ key: string }>("/integration/key", "POST", { replace })).key);
      setConfirming(false);
    } catch (failure) {
      setError(errorMessage(failure, "Не вдалося створити ключ. Оновіть сторінку перед повтором."));
      setConfirming(false);
    } finally {
      setBusy(false);
      void client.invalidateQueries({ queryKey: ["integration"] });
    }
  }

  if (integration.isPending) return <p className="muted page">Завантажуємо налаштування…</p>;
  if (!integration.data) return <p className="notice error page">{errorMessage(integration.error, "Не вдалося завантажити інтеграцію.")}</p>;
  const data = integration.data;
  const widget = new URL(data.widget_url);
  const embed = `<iframe src="${widget.href}" title="Вибір пункту доставки"></iframe>`;
  const orderExample =
    `POST ${widget.origin}/api/v1/orders\n` +
    JSON.stringify(
      {
        delivery_id: "ідентифікатор з віджета",
        external_order_id: "DEMO-1042",
        delivery_payer: "CUSTOMER",
        allow_alternatives: false,
        contact: { name: "Тестовий покупець", phone: "+380000000001" },
        items: [{ name: "Кобзар — Тарас Шевченко", quantity: 1, unit_price_kop: 36000 }],
      },
      null,
      2,
    );

  return (
    <div className="integration page">
      <section className="card stack">
        <h2>Віджет оформлення</h2>
        <dl className="facts">
          <dt>Ідентифікатор магазину</dt>
          <dd className="mono">{data.shop_id}</dd>
          <dt>Дозволений origin</dt>
          <dd className="mono">{data.allowed_origin ?? "Очікує налаштування"}</dd>
        </dl>
        <Secret label="HTML-код віджета" value={embed} />
        <p className="muted small">
          Перевіряйте джерело iframe та origin {widget.origin}. Подія <code>delivery.selected</code> містить <code>delivery_id</code>, чинний 30 хвилин.
        </p>
      </section>

      <section className="card stack">
        <h2>Партнерський API</h2>
        {key ? (
          <>
            <p className="notice warn">Ключ показано один раз. Скопіюйте його й збережіть у налаштуваннях сервера магазину.</p>
            <Secret label="Приватний API-ключ" value={key} />
            <button type="button" className="button ghost start" onClick={() => setKey(null)}>
              Приховати ключ
            </button>
          </>
        ) : (
          data.can_manage_key && (
            <div className="key-row">
              <span className={`badge ${data.has_key ? "good" : "warn"}`}>{data.has_key ? "Ключ активний" : "Ключ не створено"}</span>
              <button type="button" className="button" disabled={busy} onClick={() => (data.has_key ? setConfirming(true) : void issue(false))}>
                {data.has_key ? "Замінити ключ" : "Створити ключ"}
              </button>
            </div>
          )
        )}
        {error && <p className="notice error">{error}</p>}
        <p className="small">
          Додавайте ключ у заголовок <code>Authorization: Bearer &lt;shop-key&gt;</code> лише в серверних запитах.
        </p>
        <details className="examples">
          <summary>Приклади запитів</summary>
          <pre>{orderExample}</pre>
          <pre>{`POST ${widget.origin}/api/v1/orders/cancellations\n{"external_order_id":"DEMO-1042"}`}</pre>
          <p className="muted small">Передайте покупку після оформлення. Для повтору використайте той самий номер і ті самі дані. Скасування — за номером магазину.</p>
        </details>
        <a className="button ghost start" href="/docs/partner-api.html" target="_blank" rel="noopener">
          <Icon name="book" /> Партнерський довідник
        </a>
      </section>

      <Dialog
        open={confirming}
        title="Замінити API-ключ?"
        onClose={() => setConfirming(false)}
        busy={busy}
        footer={
          <>
            <span className="spacer" />
            <button type="button" className="button secondary" onClick={() => setConfirming(false)} disabled={busy}>
              Скасувати
            </button>
            <button type="button" className="button danger" onClick={() => void issue(true)} disabled={busy}>
              Замінити
            </button>
          </>
        }
      >
        <p>Старий ключ одразу перестане працювати. Сервер магазину не зможе передавати замовлення, доки ви не збережете новий ключ.</p>
      </Dialog>
    </div>
  );
}
