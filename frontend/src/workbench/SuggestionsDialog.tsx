import { useCallback, useEffect, useState } from "react";
import { errorMessage, request } from "../api/client";
import type { Assignment, Batch, Contact, Suggestion, SuggestionPage } from "../api/types";
import { amount, carrier, days, orders } from "../format";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { useToast } from "../ui/Toast";
import { useOrderActions } from "./actions";

const skipText = {
  LOCKED: "маршрут зафіксовано",
  NOT_ALLOWED: "покупець не дозволив інші пункти",
  DECIDED: "рішення покупця вже записано",
  DECLINED: "покупець відмовився",
} as const;

function points(rows: Assignment[]) {
  return [...new Map(rows.map((row) => [row.point_id, `${carrier(row.carrier_code)} · ${row.point_address ?? "адресу не вказано"}${row.distance_m ? ` · ${row.distance_m} м` : ""}`])).values()];
}

/** Batch-wide search for cheaper points. Nothing changes until the manager records that a buyer agreed. */
export function SuggestionsDialog({ batch, onClose }: { batch: Batch | null; onClose: () => void }) {
  return (
    <Dialog open={!!batch} title="Найкращий варіант для партії" onClose={onClose} variant="wide">
      {batch && <Suggestions key={batch.id} batch={batch} />}
    </Dialog>
  );
}

function Suggestions({ batch }: { batch: Batch }) {
  const notify = useToast();
  const { withRevision, settle } = useOrderActions();
  const [page, setPage] = useState<SuggestionPage | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>("load");
  const [contacts, setContacts] = useState<Record<string, Contact>>({});

  const load = useCallback(
    async (revision?: number) => {
      setBusy("load");
      setError(null);
      try {
        const body = (value: number) => request<SuggestionPage>(`/batches/${batch.id}/suggestions`, "POST", { revision: value });
        setPage(revision == null ? await withRevision(batch.id, body) : await body(revision));
      } catch (failure) {
        setError(failure);
      } finally {
        setBusy(null);
      }
    },
    [batch.id, withRevision],
  );

  useEffect(() => void load(), [load]);

  async function decide(item: Suggestion, kind: "approved" | "declined") {
    if (!page) return;
    setBusy(item.order_id);
    try {
      const result = await request<{ revision: number }>(`/batches/${batch.id}/orders/${item.order_id}/decisions`, "POST", {
        revision: page.revision,
        token: item.token,
        kind,
        ...(kind === "approved" ? { choice: item.choice } : {}),
      });
      notify(kind === "approved" ? `${item.external_order_id}: згоду записано, план перераховано.` : `${item.external_order_id}: відмову записано.`, "success");
      settle();
      await load(result.revision);
    } catch (failure) {
      notify(errorMessage(failure, "Дані партії змінилися. Перелік оновлено."), "error");
      await load();
    } finally {
      setBusy(null);
    }
  }

  async function showContact(orderId: string) {
    try {
      const contact = await request<Contact>(`/orders/${orderId}/contact`);
      setContacts((all) => ({ ...all, [orderId]: contact }));
    } catch (failure) {
      notify(errorMessage(failure, "Не вдалося завантажити контакт."), "error");
    }
  }

  if (!page) {
    return error ? (
      <div className="stack">
        <p className="notice error">{errorMessage(error, "Не вдалося розрахувати варіанти.")}</p>
        <button type="button" className="button secondary start" onClick={() => void load()}>
          Повторити
        </button>
      </div>
    ) : (
      <p className="muted">Перевіряємо інші пункти для кожного замовлення…</p>
    );
  }

  const savings = page.items.filter((item) => item.reason === "SAVING");
  const replacements = page.items.length - savings.length;
  const customer = savings.reduce((sum, item) => sum + Math.max(item.customer_saving_kop, 0), 0);
  const store = savings.reduce((sum, item) => sum + (item.store_saving_kop ?? 0), 0);
  const grouped = (Object.keys(skipText) as (keyof typeof skipText)[])
    .map((reason) => [reason, page.skipped.filter((item) => item.reason === reason)] as const)
    .filter(([, items]) => items.length > 0);

  return (
    <div className="stack">
      {savings.length > 0 && (
        <div className="notice good">
          <strong>
            Можна заощадити ще {amount(customer + store)} — якщо {savings.length === 1 ? "покупець погодиться" : `погодяться покупці (${savings.length})`}.
          </strong>
          <p className="small">Покупцям {amount(customer)}, магазину {amount(store)}. Оцінка для кожного замовлення окремо; після кожної згоди план перераховується.</p>
        </div>
      )}
      {replacements > 0 && (
        <div className="notice warn">
          <strong>Для {orders(replacements)} пункт покупця не приймає посилку.</strong> Запропонуйте найближчий придатний пункт.
        </div>
      )}
      {!page.items.length && (
        <div className="notice warn">
          <strong>Дешевших варіантів зараз немає. Перевірено {orders(page.checked_count)}.</strong>
        </div>
      )}
      <p className="muted small">Інший пункт застосовується лише після згоди покупця. Зателефонуйте, запропонуйте варіант і запишіть відповідь.</p>

      <ul className="suggestion-list">
        {page.items.map((item) => {
          const contact = contacts[item.order_id];
          const working = busy === item.order_id;
          return (
            <li key={item.order_id} className="card suggestion">
              <div className="suggestion-head">
                <strong className="order-number">{item.external_order_id}</strong>
                {item.reason === "INITIAL_UNAVAILABLE" ? (
                  <span className="badge bad">Пункт покупця не приймає посилку</span>
                ) : (
                  item.proposed.recommendation === "MANAGER_DECISION" && <span className="badge warn">Магазин доплачує — рішення за вами</span>
                )}
                {item.reason === "SAVING" && <span className="chip good">−{amount(item.customer_saving_kop + (item.store_saving_kop ?? 0))}</span>}
              </div>
              <div className="route-change">
                <div>
                  <p className="label">Зараз</p>
                  {points(item.current.assignments).map((text) => (
                    <p key={text} className="small">{text}</p>
                  ))}
                  {item.reason === "INITIAL_UNAVAILABLE" ? (
                    <p className="small bad">Пункт, який вибрав покупець, не може прийняти ці коробки.</p>
                  ) : (
                    <p className="muted small">покупець {amount(item.current.customer_kop)} · {days(item.current.days)}</p>
                  )}
                </div>
                <Icon name="arrow" />
                <div>
                  <p className="label">Пропозиція{item.choice === "best_split" ? " · два пункти" : ""}</p>
                  {points(item.proposed.assignments).map((text) => (
                    <p key={text} className="small"><strong>{text}</strong></p>
                  ))}
                  <p className="muted small">покупець {amount(item.proposed.customer_kop)} · {days(item.proposed.days)}</p>
                </div>
              </div>
              <p className="small">
                {item.customer_saving_kop > 0 && <span className="good-text">Покупець заощадить {amount(item.customer_saving_kop)}. </span>}
                {item.store_saving_kop != null && item.store_saving_kop !== 0 && (
                  <span className={item.store_saving_kop > 0 ? "good-text" : "warn-text"}>
                    {item.store_saving_kop > 0 ? `Магазин заощадить ${amount(item.store_saving_kop)}.` : `Магазин доплатить ${amount(-item.store_saving_kop)}.`}
                  </span>
                )}
              </p>
              <div className="actions">
                {contact ? (
                  <a className="button secondary small" href={`tel:${contact.phone}`}>
                    <Icon name="phone" size={16} /> {contact.name} · {contact.phone}
                  </a>
                ) : (
                  <button type="button" className="button ghost small" onClick={() => void showContact(item.order_id)}>
                    <Icon name="phone" size={16} /> Контакт
                  </button>
                )}
                <span className="spacer" />
                <button type="button" className="button ghost small" disabled={!!busy} onClick={() => void decide(item, "declined")}>
                  Відмовився
                </button>
                <button type="button" className="button small" disabled={!!busy} onClick={() => void decide(item, "approved")}>
                  <Icon name="check" size={16} /> {working ? "Записуємо…" : "Покупець погодився"}
                </button>
              </div>
            </li>
          );
        })}
      </ul>

      {grouped.length > 0 && (
        <details className="skipped">
          <summary>Не перевірялися: {orders(page.skipped.length)}</summary>
          <ul>
            {grouped.map(([reason, items]) => (
              <li key={reason} className="small">
                <strong>{skipText[reason]}:</strong> {items.map((item) => item.external_order_id).join(", ")}
              </li>
            ))}
          </ul>
        </details>
      )}
      {busy === "load" && page && <p className="muted small">Оновлюємо…</p>}
    </div>
  );
}
