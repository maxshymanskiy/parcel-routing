import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { errorMessage, request } from "../api/client";
import { hasPendingParcels, useBatch, usePlan, useWorkingBatch } from "../api/queries";
import type { Batch, BatchOrder, Calculation, Contact, Plan, PlanVersion, PlanVersionSummary, RegistrationPage, Strategy, Suggestion } from "../api/types";
import { amount, batchName, boxes, carrier, change, days, issues, orders, payer, strategies, tone, when } from "../format";
import { Assignments } from "../ui/Assignments";
import { Icon } from "../ui/Icon";
import { LockBadge } from "../ui/LockBadge";
import { RouteChanged } from "../ui/RouteChanged";
import { useToast } from "../ui/Toast";
import { useOrderActions } from "../workbench/actions";
import { EconomyTiles } from "../workbench/EconomyTiles";
import { NewBatchDialog } from "../workbench/NewBatchDialog";
import { orderDeltas, pendingOrders } from "../workbench/plan";
import { pointLines, routeChanged, useTrial, useTrialDecision, type TrialView } from "../workbench/trial";
import { useWorkbench } from "../workbench/Workbench";

type Tab = "plan" | "shipments" | "history";

export function BatchPage() {
  const { id } = useParams();
  const batch = useBatch(id);
  const plan = usePlan(batch.data);
  const trial = useTrial(batch.data);
  const [workingId, setWorking] = useWorkingBatch();
  const { withRevision, settle } = useOrderActions();
  const notify = useToast();
  const [tab, setTab] = useState<Tab>("plan");
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);

  if (batch.isPending) return <p className="muted page">Завантажуємо партію…</p>;
  if (batch.isError || !batch.data)
    return (
      <div className="stack page">
        <p className="notice error">{errorMessage(batch.error, "Не вдалося відкрити партію.")}</p>
        <Link to="/batches">До списку партій</Link>
      </div>
    );

  const data = batch.data;
  const pending = pendingOrders(data);
  const pendingBoxes = pending.reduce((total, order) => total + order.parcels.filter((parcel) => !parcel.handed_over_at).length, 0);
  const { deltas } = orderDeltas(data, plan.data);
  const locked = plan.data?.locked_order_ids.length ?? 0;

  async function changeStrategy(strategy: Strategy) {
    setBusy(true);
    try {
      await withRevision(data.id, (revision) => request<Batch>(`/batches/${data.id}`, "PATCH", { revision, strategy }));
      notify(`Стратегія: ${strategies[strategy]}.`, "success");
    } catch (error) {
      notify(errorMessage(error, "Не вдалося змінити стратегію."), "error");
    } finally {
      settle();
      setBusy(false);
    }
  }

  return (
    <div className="stack page">
      <div className="page-head">
        <div className="stack tight">
          <Link className="back" to="/batches">
            <Icon name="back" /> Партії
          </Link>
          <h2 className="page-title">
            {batchName(data)}
            {!data.is_open ? (
              <span className="badge">Закрита · усі коробки передано</span>
            ) : data.id === workingId ? (
              <span className="badge good">Робоча на дошці</span>
            ) : (
              <button type="button" className="button ghost small" onClick={() => setWorking(data.id)}>
                Зробити робочою
              </button>
            )}
          </h2>
          <p className="muted small">Створено {when(data.created_at)}</p>
        </div>
        {data.is_open ? (
        <div className="actions">
          <div className="segmented" role="radiogroup" aria-label="Стратегія плану">
            {(Object.keys(strategies) as Strategy[]).map((code) => (
              <button key={code} type="button" role="radio" aria-checked={data.strategy === code} disabled={busy} onClick={() => data.strategy !== code && void changeStrategy(code)}>
                {strategies[code]}
              </button>
            ))}
          </div>
          <button type="button" className="button" onClick={() => setAdding(true)}>
            <Icon name="plus" /> Додати замовлення
          </button>
        </div>
        ) : (
          <Link className="button secondary" to="/sent">
            Відправлені <Icon name="arrow" size={16} />
          </Link>
        )}
      </div>

      <section className="kpis" aria-label="Підсумок партії">
        <article className="kpi">
          <p className="kpi-label">Замовлення</p>
          <p className="kpi-value">{data.orders.length}</p>
          <p className="kpi-note">
            у роботі: {pending.length}
            {locked ? ` · зафіксовано ${locked}` : ""}
          </p>
        </article>
        <article className="kpi">
          <p className="kpi-label">До передачі</p>
          <p className="kpi-value">{pendingBoxes}</p>
          <p className="kpi-note">{boxes(pendingBoxes).replace(/^\d+ /, "")} оператору</p>
        </article>
        <EconomyTiles calculation={plan.data} loading={plan.isFetching} trial={data.is_open ? trial : undefined} />
      </section>

      <div className="segmented tabs" role="tablist" aria-label="Розділи партії">
        {(
          [
            ["plan", "План і замовлення"],
            ["shipments", "Накладні"],
            ["history", "Історія планів"],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>
            {label}
          </button>
        ))}
      </div>

      {tab === "plan" && <PlanTab batch={data} calculation={plan.data} loading={plan.isFetching} error={plan.error} deltas={deltas} trial={trial} />}
      {tab === "shipments" && <ShipmentsTab batch={data} />}
      {tab === "history" && <HistoryTab batch={data} />}

      <NewBatchDialog open={adding} batch={data} onClose={() => setAdding(false)} />
    </div>
  );
}

interface PlanTabProps {
  batch: Batch;
  calculation?: Calculation;
  loading: boolean;
  error: unknown;
  deltas: Map<string, number | null>;
  trial: TrialView;
}

function PlanTab({ batch, calculation, loading, error, deltas, trial }: PlanTabProps) {
  const workbench = useWorkbench();
  const { returnToPreparation, settle } = useOrderActions();
  const notify = useToast();
  const [acknowledged, setAcknowledged] = useState(false);
  const [busy, setBusy] = useState(false);
  const { decide, busy: deciding } = useTrialDecision(batch.id, trial.page);
  const plan = calculation?.plan;
  const planned = new Map(plan?.orders.map((order) => [order.order_id, order]));
  const done = batch.orders.filter((order) => order.parcels.every((parcel) => parcel.handed_over_at));

  async function run(label: string, action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
      notify(label, "success");
    } catch (failure) {
      notify(errorMessage(failure, "Дію не виконано. Дані оновлено — повторіть."), "error");
    } finally {
      settle();
      setBusy(false);
    }
  }

  if (!hasPendingParcels(batch))
    return <p className="empty card">{batch.orders.length ? "Усі коробки передано оператору." : "До партії ще не додано замовлень."}</p>;

  return (
    <div className="stack">
      {loading && !plan && <p className="muted">Розраховуємо план…</p>}
      {!!error && <p className="notice error">{errorMessage(error, "Не вдалося розрахувати план.")}</p>}
      {plan && plan.coverage_warnings.length > 0 && (
        <div className="notice warn">
          <strong>Тарифне покриття неповне.</strong>
          <ul>
            {issues(plan.coverage_warnings).map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </div>
      )}

      {trial.on && <TrialBar trial={trial} />}

      <ul className="plan-list">
        {pendingOrders(batch).map((order) => {
          const proposal = trial.byOrder.get(order.order_id);
          if (proposal)
            return (
              <TrialCard
                key={order.order_id}
                batch={batch}
                order={order}
                item={proposal}
                busy={!!deciding || trial.stale}
                working={deciding === order.order_id}
                onDecide={(kind) => void decide(proposal, kind)}
              />
            );
          const item = planned.get(order.order_id);
          const changed = routeChanged(item?.assignments, order.pickup_point_id);
          const locked = calculation?.locked_order_ids.includes(order.order_id) ?? false;
          const handed = order.parcels.filter((parcel) => parcel.handed_over_at).length;
          const delta = deltas.get(order.order_id);
          return (
            <li key={order.order_id} className="card plan-card" data-locked={locked || undefined} data-changed={changed || undefined}>
              <div className="plan-card-head">
                <button type="button" className="link-button order-number" onClick={() => workbench.details({ order, stage: "batched", batchId: batch.id })}>
                  {order.external_order_id}
                </button>
                {locked && <LockBadge />}
                {changed && <RouteChanged initial={order.pickup_point_address} />}
                {plan && (
                  <span className={`chip ${tone(delta)}`} title="Різниця тарифу до початкового пункту">
                    {change(delta)}
                  </span>
                )}
              </div>
              <p className="muted small">
                {payer(order.delivery_payer)} · передано {handed} з {order.parcels.length}
                {item?.assignments.length ? ` · покупець ${amount(item.customer_kop)} · ${days(item.days)}` : ""}
                {changed ? ` · покупець обирав: ${order.pickup_point_address ?? "адресу не вказано"}` : ""}
              </p>
              {item && <Assignments rows={item.assignments} />}
              {issues(item?.issues).map((text) => (
                <p key={text} className="small warn-text">
                  <Icon name="alert" size={14} /> {text}
                </p>
              ))}
              <div className="actions">
                <button type="button" className="button small" onClick={() => workbench.handover(order)}>
                  <Icon name="truck" size={16} /> Передати перевізнику
                </button>
                <button type="button" className="button secondary small" onClick={() => workbench.compare(batch, order.order_id)}>
                  <Icon name="pin" size={16} /> Пункти на карті
                </button>
                {calculation && locked && (
                  <button
                    type="button"
                    className="button ghost small"
                    disabled={busy}
                    onClick={() => run("Фіксацію знято.", () => request(`/batches/${batch.id}/orders/${order.order_id}/route-lock?revision=${calculation.revision}`, "DELETE"))}
                  >
                    Зняти фіксацію
                  </button>
                )}
                {calculation && !locked && !!item?.assignments.length && (
                  <button
                    type="button"
                    className="button ghost small"
                    disabled={busy}
                    onClick={() =>
                      run("Маршрут зафіксовано.", () =>
                        request(`/batches/${batch.id}/orders/${order.order_id}/route-lock`, "POST", { revision: calculation.revision, token: calculation.token }),
                      )
                    }
                  >
                    <Icon name="lock" size={16} /> Зафіксувати
                  </button>
                )}
                {handed === 0 && !locked && (
                  <button type="button" className="button ghost small" disabled={busy} onClick={() => void returnToPreparation(order, batch.id)}>
                    <Icon name="back" size={16} /> На підготовку
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>

      {done.length > 0 && <p className="muted small">Повністю передано: {done.map((order) => order.external_order_id).join(", ")}.</p>}

      {calculation && plan && plan.totals.complete && plan.orders.length > 0 && !trial.byOrder.size && (
        <div className="card confirm-bar">
          <p className="small">
            <strong>План партії: {amount(plan.totals.store_total_kop + plan.totals.customer_total_kop)}</strong>
            <span className="muted"> · {orders(plan.orders.length)} · збережіть, щоб зафіксувати версію в історії</span>
          </p>
          {plan.coverage_warnings.length > 0 && (
            <label className="check">
              <input type="checkbox" checked={acknowledged} onChange={(event) => setAcknowledged(event.target.checked)} />
              <span>Я переглянув попередження щодо тарифного покриття.</span>
            </label>
          )}
          <button
            type="button"
            className="button"
            disabled={busy}
            onClick={() =>
              run("План збережено.", () =>
                request(`/batches/${batch.id}/plan-versions`, "POST", {
                  revision: calculation.revision,
                  token: calculation.token,
                  acknowledge_coverage: acknowledged,
                }),
              )
            }
          >
            <Icon name="check" /> Підтвердити план
          </button>
        </div>
      )}
    </div>
  );
}

const skipText = {
  LOCKED: "маршрут зафіксовано",
  NOT_ALLOWED: "покупець не дозволив інші пункти",
  DECIDED: "відповідь покупця вже записано",
  DECLINED: "покупець відмовився",
} as const;

function TrialBar({ trial }: { trial: TrialView }) {
  const skipped = trial.page?.skipped ?? [];
  return (
    <div className="trial-bar" role="status">
      <div className="stack tight">
        {trial.error ? (
          <strong>{errorMessage(trial.error, "Не вдалося розрахувати пробний варіант.")}</strong>
        ) : !trial.page ? (
          <strong>Шукаємо кращі пункти для кожного замовлення…</strong>
        ) : trial.byOrder.size ? (
          <>
            <strong>
              Пробний варіант змінює {orders(trial.byOrder.size)}
              {trial.saving > 0 ? ` і заощаджує ще ${amount(trial.saving)}` : ""}. Він ще не збережений.
            </strong>
            <span className="small">
              Підсвічені картки показують запропонований пункт. Зателефонуйте покупцю й запишіть відповідь: після згоди пункт зміниться, після відмови
              залишиться обраний покупцем. Інші замовлення без змін.
            </span>
          </>
        ) : (
          <strong>Кращих варіантів зараз немає. Перевірено {orders(trial.page.checked_count)}.</strong>
        )}
        {skipped.length > 0 && (
          <span className="small muted">
            Без змін: {skipped.map((item) => `${item.external_order_id} (${skipText[item.reason]})`).join(", ")}.
          </span>
        )}
      </div>
      <button type="button" className="button secondary small" onClick={trial.stop}>
        <Icon name="close" size={16} /> Сховати
      </button>
    </div>
  );
}

interface TrialCardProps {
  batch: Batch;
  order: BatchOrder;
  item: Suggestion;
  busy: boolean;
  working: boolean;
  onDecide: (kind: "approved" | "declined") => void;
}

/** An order shown with its proposed point: highlighted until the buyer's answer is recorded. */
function TrialCard({ batch, order, item, busy, working, onDecide }: TrialCardProps) {
  const workbench = useWorkbench();
  const notify = useToast();
  const [contact, setContact] = useState<Contact | null>(null);
  const handed = order.parcels.filter((parcel) => parcel.handed_over_at).length;
  const saving = item.customer_saving_kop + (item.store_saving_kop ?? 0);

  async function showContact() {
    try {
      setContact(await request<Contact>(`/orders/${order.order_id}/contact`));
    } catch (failure) {
      notify(errorMessage(failure, "Не вдалося завантажити контакт."), "error");
    }
  }

  return (
    <li className="card plan-card" data-trial>
      <div className="plan-card-head">
        <button type="button" className="link-button order-number" onClick={() => workbench.details({ order, stage: "batched", batchId: batch.id })}>
          {order.external_order_id}
        </button>
        <span className="trial-badge">Пробний варіант · не підтверджено</span>
        {item.reason === "INITIAL_UNAVAILABLE" ? (
          <span className="badge bad">Пункт покупця не приймає посилку</span>
        ) : (
          item.proposed.recommendation === "MANAGER_DECISION" && <span className="badge warn">Магазин доплачує — рішення за вами</span>
        )}
        {item.reason === "SAVING" && (
          <span className={`chip ${tone(saving)}`} title="Економія проти поточного пункту">
            {change(saving)}
          </span>
        )}
      </div>
      <p className="muted small">
        {payer(order.delivery_payer)} · передано {handed} з {order.parcels.length} · покупець {amount(item.proposed.customer_kop)} · {days(item.proposed.days)}
        {item.choice === "best_split" ? " · два пункти" : ""}
      </p>
      <p className="trial-was small">
        Зараз: <s>{pointLines(item.current.assignments).join(" / ") || order.pickup_point_address || "пункт покупця"}</s>
        {item.reason === "SAVING" && <span className="muted"> · покупець {amount(item.current.customer_kop)} · {days(item.current.days)}</span>}
      </p>
      <Assignments rows={item.proposed.assignments} />
      <div className="actions">
        <button type="button" className="button small" disabled={busy} onClick={() => onDecide("approved")}>
          <Icon name="check" size={16} /> {working ? "Записуємо…" : "Покупець погодився"}
        </button>
        <button type="button" className="button secondary small" disabled={busy} onClick={() => onDecide("declined")}>
          Відмовився
        </button>
        {contact ? (
          <a className="button ghost small" href={`tel:${contact.phone}`}>
            <Icon name="phone" size={16} /> {contact.name} · {contact.phone}
          </a>
        ) : (
          <button type="button" className="button ghost small" onClick={() => void showContact()}>
            <Icon name="phone" size={16} /> Контакт
          </button>
        )}
        <button type="button" className="button ghost small" onClick={() => workbench.compare(batch, order.order_id)}>
          <Icon name="pin" size={16} /> Пункти на карті
        </button>
      </div>
    </li>
  );
}

const registrationStates = { pending: "Оформлюється", unknown: "Потрібна звірка", rejected: "Відхилено", issued: "Видано" };

function ShipmentsTab({ batch }: { batch: Batch }) {
  const notify = useToast();
  const { settle } = useOrderActions();
  const [picked, setPicked] = useState<string[]>([]);
  const [page, setPage] = useState<RegistrationPage | null>(null);
  const [busy, setBusy] = useState(false);
  const loaded = useQuery({
    queryKey: ["registrations", batch.id, batch.revision],
    queryFn: () => request<RegistrationPage>(`/batches/${batch.id}/shipment-registrations`),
  });
  const data = page ?? loaded.data;
  const names = new Map(batch.orders.map((order) => [order.order_id, order.external_order_id]));
  const numbers = new Map(batch.orders.flatMap((order) => order.parcels.map((parcel) => [parcel.id, parcel.number])));

  async function register(orderIds: string[], message: string) {
    if (!data) return;
    setBusy(true);
    try {
      setPage(await request<RegistrationPage>(`/batches/${batch.id}/shipment-registrations`, "POST", { revision: data.revision, order_ids: orderIds }));
      setPicked([]);
      notify(message, "success");
    } catch (error) {
      notify(errorMessage(error, "Не вдалося оформити накладні."), "error");
      setPage(null);
      void loaded.refetch();
    } finally {
      settle();
      setBusy(false);
    }
  }

  if (loaded.isPending) return <p className="muted">Завантажуємо накладні…</p>;
  if (!data) return <p className="notice error">{errorMessage(loaded.error, "Не вдалося завантажити накладні.")}</p>;
  const unresolved = data.registrations.filter((item) => item.status === "unknown" || item.status === "pending");

  return (
    <div className="stack">
      <p className="muted">
        Зафіксовано маршрутів: {data.locked_orders} з {data.total_orders}. Оформлення доступне для зафіксованих замовлень.
      </p>
      {data.orders.length > 0 && (
        <div className="card stack">
          <h3>Готові до оформлення</h3>
          <div className="check-list">
            {data.orders.map((order) => (
              <label key={order.order_id} className="check-row">
                <input
                  type="checkbox"
                  checked={picked.includes(order.order_id)}
                  onChange={(event) => setPicked((ids) => (event.target.checked ? [...ids, order.order_id] : ids.filter((id) => id !== order.order_id)))}
                />
                <strong>{order.external_order_id}</strong>
              </label>
            ))}
          </div>
          {data.drafts.length > 0 && (
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th>Замовлення</th>
                    <th>Перевізник</th>
                    <th>Коробки</th>
                    <th>Пункт</th>
                  </tr>
                </thead>
                <tbody>
                  {data.drafts.map((draft) => (
                    <tr key={draft.order_id + draft.carrier_code + draft.point_id}>
                      <td>{names.get(draft.order_id)}</td>
                      <td>{carrier(draft.carrier_code)}</td>
                      <td>{draft.parcel_ids.map((id) => numbers.get(id) ?? id).join(", ")}</td>
                      <td>{draft.point_address ?? draft.point_id}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="actions">
            <button type="button" className="button" disabled={busy || !picked.length} onClick={() => void register(picked, "Результати оформлення оновлено.")}>
              Оформити тестові накладні {picked.length ? `(${picked.length})` : ""}
            </button>
          </div>
        </div>
      )}
      {data.registrations.length > 0 ? (
        <div className="table-scroll card flush">
          <table className="table">
            <thead>
              <tr>
                <th>Замовлення</th>
                <th>Перевізник</th>
                <th>Стан</th>
                <th>Номер накладної</th>
              </tr>
            </thead>
            <tbody>
              {data.registrations.map((item) => (
                <tr key={item.id}>
                  <td>{names.get(item.order_id) ?? item.order_external_id ?? item.order_id}</td>
                  <td>{carrier(item.carrier_code)}</td>
                  <td>
                    <span className={`badge ${item.status === "issued" ? "good" : item.status === "rejected" ? "bad" : "warn"}`}>{registrationStates[item.status]}</span>
                    {item.error_code && <small className="muted"> {item.error_code}</small>}
                  </td>
                  <td className="mono">{item.tracking_number ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        !data.orders.length && <p className="empty card">Накладних ще немає. Зафіксуйте маршрути на вкладці «План і замовлення».</p>
      )}
      {unresolved.length > 0 && (
        <div className="actions">
          {[...new Set(unresolved.map((item) => item.order_id))].map((orderId) => (
            <button key={orderId} type="button" className="button secondary" disabled={busy} onClick={() => void register([orderId], "Результати звірки оновлено.")}>
              Звірити · {names.get(orderId) ?? orderId}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function HistoryTab({ batch }: { batch: Batch }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const versions = useQuery({ queryKey: ["versions", batch.id], queryFn: () => request<PlanVersionSummary[]>(`/batches/${batch.id}/plan-versions`) });
  const version = useQuery({
    queryKey: ["versions", batch.id, openId],
    enabled: !!openId,
    queryFn: () => request<PlanVersion>(`/batches/${batch.id}/plan-versions/${openId}`),
  });

  if (versions.isPending) return <p className="muted">Завантажуємо історію…</p>;
  if (!versions.data?.length) return <p className="empty card">Збережених планів поки немає. Підтвердьте план на першій вкладці.</p>;
  return (
    <div className="history">
      <ul className="version-list">
        {versions.data.map((item) => (
          <li key={item.id}>
            <button type="button" className="choice" aria-pressed={openId === item.id} onClick={() => setOpenId(item.id)}>
              <strong>Ревізія {item.revision}</strong>
              <small className="muted">{when(item.created_at)}</small>
            </button>
          </li>
        ))}
      </ul>
      <div className="stack">
        {!openId && <p className="muted">Виберіть версію, щоб переглянути збережений план.</p>}
        {version.data && <SavedPlan plan={version.data.plan} cancelled={version.data.cancelled_order_ids} />}
      </div>
    </div>
  );
}

function SavedPlan({ plan, cancelled }: { plan: Plan; cancelled: string[] }) {
  return (
    <div className="stack">
      <dl className="facts card">
        <dt>Витрати магазину</dt>
        <dd>{amount(plan.totals.store_total_kop)}</dd>
        <dt>Сума покупців</dt>
        <dd>{amount(plan.totals.customer_total_kop)}</dd>
        <dt>Передача</dt>
        <dd>{amount(plan.totals.handover_kop)}</dd>
      </dl>
      {plan.orders.map((order) => (
        <article key={order.order_id} className="card stack tight">
          <h3>
            {order.external_order_id} {cancelled.includes(order.order_id) && <span className="badge bad">Згодом скасовано</span>}
          </h3>
          <Assignments rows={order.assignments} />
        </article>
      ))}
    </div>
  );
}
