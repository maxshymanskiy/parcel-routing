import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useMemo, useState } from "react";
import { errorMessage, request } from "../api/client";
import { useRefreshWork } from "../api/queries";
import type { Batch, Calculation, MapPoint, TrialOption } from "../api/types";
import { amount, carrier, change, days, issues, tone } from "../format";
import { Assignments } from "../ui/Assignments";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { useToast } from "../ui/Toast";
const PointMap = lazy(() => import("./PointMap").then((module) => ({ default: module.PointMap })));

const recommendations = {
  RECOMMENDED: "Є підстава запропонувати покупцю",
  MANAGER_DECISION: "Доплата потребує рішення магазину",
  NO_IMPROVEMENT: "Переваг за обраною стратегією немає",
  INCOMPLETE: "Для порівняння бракує даних",
};

interface Choice {
  label: string;
  option?: TrialOption;
  choice?: "best_single_point" | "best_split";
  pointId?: string;
  pointIds: string[];
}

function pointLabel(point: MapPoint | undefined) {
  if (!point) return "Адресу не вказано";
  const name = carrier(point.carrier_code);
  return point.address?.startsWith(name) ? point.address : `${name} · ${point.address ?? "адресу не вказано"}`;
}

export function TrialDialog({ batch, orderId, onClose }: { batch: Batch; orderId: string | null; onClose: () => void }) {
  const entry = batch.orders.find((order) => order.order_id === orderId);
  const notify = useToast();
  const refresh = useRefreshWork();
  const [index, setIndex] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const trial = useQuery({
    queryKey: ["trial", batch.id, batch.revision, orderId],
    enabled: !!entry,
    gcTime: 0,
    retry: false,
    queryFn: () => request<Calculation>(`/batches/${batch.id}/calculate`, "POST", { revision: batch.revision, order_id: orderId }),
  });

  const view = useMemo(() => {
    const data = trial.data;
    const plan = data?.plan.trial;
    if (!data || !plan || !entry) return null;
    const points = new Map((data.map_points ?? []).map((point) => [point.id, point]));
    const options: Choice[] = [
      { label: "Поточне отримання", option: plan.current, pointIds: [...new Set(plan.current.assignments.map((box) => box.point_id))] },
    ];
    if (!options[0].pointIds.includes(entry.pickup_point_id)) options.unshift({ label: "Початковий пункт", pointIds: [entry.pickup_point_id] });
    const bestId = plan.best_single_point?.assignments[0]?.point_id;
    for (const option of plan.single_point_options) {
      options.push({
        label: (option.point_id === bestId ? "Найкращий · " : "") + pointLabel(points.get(option.point_id!)),
        option,
        choice: "best_single_point",
        pointId: option.point_id,
        pointIds: [option.point_id!],
      });
    }
    if (plan.best_split?.assignments.length) {
      options.push({
        label: "Розподіл між двома пунктами",
        option: plan.best_split,
        choice: "best_split",
        pointIds: [...new Set(plan.best_split.assignments.map((box) => box.point_id))],
      });
    }
    const best = Math.max(0, options.findIndex((option) => option.pointId === bestId));
    const canRecord = entry.allow_alternatives && !data.locked_order_ids.includes(entry.order_id);
    return { data, plan, points, options, best, canRecord };
  }, [trial.data, entry]);

  const current = view ? view.options[index ?? view.best] : null;

  async function decide(kind: "approved" | "required" | "declined", choice?: Choice) {
    if (!view || !entry) return;
    setBusy(true);
    setStatus("");
    try {
      await request(`/batches/${batch.id}/orders/${entry.order_id}/decisions`, "POST", {
        revision: view.data.revision,
        token: view.data.token,
        kind,
        choice: choice?.choice ?? null,
        point_id: choice?.pointId ?? null,
      });
      notify(kind === "declined" ? "Відмову збережено. Попередні умови діють." : "Домовленість збережено.", "success");
      void refresh();
      onClose();
    } catch (error) {
      setStatus(errorMessage(error, "Не вдалося зберегти відповідь."));
    } finally {
      setBusy(false);
    }
  }

  async function copyOffer(choice: Choice) {
    const option = choice.option!;
    const payment = entry!.delivery_payer === "STORE" ? "Доставку оплачує магазин." : `До сплати за доставку: ${amount(option.customer_kop)}.`;
    const message = `Пропонуємо отримання: ${choice.pointIds.map((id) => pointLabel(view!.points.get(id))).join("; ")}. ${payment} Орієнтовний строк: ${days(option.days)}.`;
    try {
      await navigator.clipboard.writeText(message);
      notify("Пропозицію скопійовано.", "success");
    } catch {
      setStatus(message);
    }
  }

  /** Customer saving against the current receipt; null when the options cover different parcels. */
  const customerDelta = (option: TrialOption) => {
    const current = view!.plan.current;
    const ids = new Set(current.assignments.map((box) => box.parcel_id));
    const same = ids.size === option.assignments.length && option.assignments.every((box) => ids.has(box.parcel_id));
    return same && current.customer_kop != null && option.customer_kop != null ? current.customer_kop - option.customer_kop : null;
  };

  return (
    <Dialog open={!!entry} title={<>Пункти отримання · {entry?.external_order_id}</>} onClose={onClose} variant="wide" busy={busy}>
      {trial.isPending && <p className="muted">Порівнюємо пункти…</p>}
      {trial.isError && <p className="notice error">{errorMessage(trial.error, "Не вдалося завантажити пункти.")}</p>}
      {trial.data && !view && <p className="notice">Для цього замовлення порівняння недоступне.</p>}
      {view && current && entry && (
        <div className="trial">
          <Suspense fallback={<div className="point-map" />}>
          <PointMap
            points={view.data.map_points ?? []}
            initialId={entry.pickup_point_id}
            selected={current.pointIds}
            onSelect={(id) => {
              const found = view.options.findIndex((option) => option.pointIds.includes(id));
              if (found >= 0) setIndex(found);
            }}
          />
          </Suspense>
          <div className="stack">
            <p className="muted small">
              Початковий пункт · {pointLabel(view.points.get(entry.pickup_point_id)) || entry.pickup_point_address}
            </p>
            {issues(view.plan.issues).length > 0 && (
              <ul className="issue-list">
                {issues(view.plan.issues).map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            )}
            <div className="choice-list" role="radiogroup" aria-label="Варіанти отримання">
              {view.options.map((option, i) => (
                <button
                  key={option.label + i}
                  type="button"
                  role="radio"
                  aria-checked={option === current}
                  className="choice"
                  onClick={() => setIndex(i)}
                >
                  {option.label}
                </button>
              ))}
            </div>
            <article className="card inset stack">
              <h3>{current.label}</h3>
              {!current.option?.assignments.length ? (
                <p className="muted small">Для цього пункту бракує розрахованого тарифу.</p>
              ) : (
                <>
                  <dl className="facts">
                    <dt>Покупець</dt>
                    <dd>
                      {amount(current.option.customer_kop)} · {days(current.option.days)}
                    </dd>
                    <dt>Магазин за партію</dt>
                    <dd>{amount(current.option.store_batch_kop)}</dd>
                    {current.choice && (
                      <>
                        <dt>Різниця для покупця</dt>
                        <dd className={tone(customerDelta(current.option))}>{change(customerDelta(current.option))}</dd>
                        <dt>Різниця для магазину</dt>
                        <dd className={tone(current.option.store_delta_kop == null ? null : -current.option.store_delta_kop)}>
                          {change(current.option.store_delta_kop == null ? null : -current.option.store_delta_kop)}
                        </dd>
                      </>
                    )}
                  </dl>
                  {current.choice && <p className="muted small">{recommendations[current.option.recommendation]}</p>}
                  {current.choice && view.canRecord && (
                    <div className="actions">
                      <button type="button" className="button" disabled={busy} onClick={() => decide("approved", current)}>
                        <Icon name="check" /> Покупець погодився
                      </button>
                      {current.choice === "best_single_point" && (
                        <button type="button" className="button secondary" disabled={busy} onClick={() => decide("required", current)}>
                          Обрав лише цей пункт
                        </button>
                      )}
                      <button type="button" className="button ghost" onClick={() => void copyOffer(current)}>
                        <Icon name="copy" /> Текст пропозиції
                      </button>
                    </div>
                  )}
                  <details>
                    <summary>Коробки, тарифи й відстані</summary>
                    <Assignments rows={current.option.assignments} />
                  </details>
                </>
              )}
            </article>
            {view.canRecord && view.options.some((option) => option.choice) && (
              <button type="button" className="button ghost danger" disabled={busy} onClick={() => decide("declined")}>
                Покупець відмовився від змін
              </button>
            )}
            {status && (
              <p className="notice" role="status">
                {status}
              </p>
            )}
          </div>
        </div>
      )}
    </Dialog>
  );
}
