import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  MouseSensor,
  TouchSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type Announcements,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { errorMessage } from "../api/client";
import { useBatch, useBatches, useOrders, usePlan, useRefreshWork, useWorkingBatch } from "../api/queries";
import type { BatchOrder, OrderBase, PreparingOrder, Stage, Suggestion } from "../api/types";
import { batchName, boxes, change, linesSummary, payer, tone } from "../format";
import { Icon } from "../ui/Icon";
import { LockBadge } from "../ui/LockBadge";
import { RouteChanged } from "../ui/RouteChanged";
import { useToast } from "../ui/Toast";
import { useOrderActions } from "../workbench/actions";
import { EconomyTiles } from "../workbench/EconomyTiles";
import { NewBatchDialog } from "../workbench/NewBatchDialog";
import { orderDeltas, pendingOrders } from "../workbench/plan";
import { pointLines, routeChanged, useTrial } from "../workbench/trial";
import { useWorkbench } from "../workbench/Workbench";
import { StageStrip, type StageStep } from "./StageStrip";

type BoardStage = Exclude<Stage, "sent">;
interface CardOrder extends OrderBase {
  parcel_count?: number;
  ready_for_batch?: boolean;
  handed_over_count?: number;
  locked?: boolean;
  /** Buyer's point replaced in the plan after an agreement. */
  changed?: boolean;
  /** Unsaved proposal shown while the batch is in the trial view. */
  trial?: Suggestion;
}
interface Drag {
  order: CardOrder;
  stage: BoardStage;
}

const columns: { stage: BoardStage; title: string; hint: string }[] = [
  { stage: "accepted", title: "Нові", hint: "Очікують на пакування" },
  { stage: "preparing", title: "Підготовка", hint: "Виміри коробок" },
  { stage: "batched", title: "У партії", hint: "Передача оператору" },
];

/** Why a card cannot go to a column, or null when the move is allowed. */
function refusal({ order, stage }: Drag, to: BoardStage): string | null {
  if (stage === to) return "";
  if (to === "accepted") return "Замовлення не повертається до нових.";
  if (stage === "accepted" && to === "batched") return "Спершу почніть пакування й збережіть виміри.";
  if (stage === "preparing" && to === "batched" && !order.ready_for_batch) return "Бракує ваги коробок — відкрийте пакування.";
  if (stage === "batched" && to === "preparing" && (order.handed_over_count ?? 0) > 0) return "Передане замовлення не повертається на підготовку.";
  if (stage === "batched" && to === "preparing" && order.locked) return "Маршрут зафіксовано. Зніміть фіксацію на сторінці партії.";
  return null;
}

type FilterKey = "ready" | "locked" | "store" | "customer" | "alternatives";

/** Quick filters; chips of one group exclude each other, different groups narrow the cards together. */
const filters: { key: FilterKey; label: string; group: string; test: (order: CardOrder) => boolean }[] = [
  { key: "ready", label: "Готові до партії", group: "state", test: (order) => order.ready_for_batch === true },
  { key: "locked", label: "Зафіксовані", group: "state", test: (order) => !!order.locked },
  { key: "store", label: "Платить магазин", group: "payer", test: (order) => order.delivery_payer === "STORE" },
  { key: "customer", label: "Платить покупець", group: "payer", test: (order) => order.delivery_payer === "CUSTOMER" },
  { key: "alternatives", label: "Можна інший пункт", group: "alternatives", test: (order) => order.allow_alternatives },
];

const announcements: Announcements = {
  onDragStart: ({ active }) => `Взято замовлення ${(active.data.current as Drag).order.external_order_id}.`,
  onDragOver: ({ over }) => (over ? `Над колонкою «${columns.find((c) => c.stage === over.id)?.title}».` : "Поза колонками."),
  onDragEnd: ({ over }) => (over ? `Відпущено в колонці «${columns.find((c) => c.stage === over.id)?.title}».` : "Переміщення скасовано."),
  onDragCancel: () => "Переміщення скасовано.",
};

export function Board() {
  const accepted = useOrders("accepted");
  const preparing = useOrders("preparing");
  const sent = useOrders("sent");
  const batches = useBatches();
  const [workingId, setWorking] = useWorkingBatch();
  const working = batches.data?.find((item) => item.id === workingId);
  const batch = useBatch(working?.id);
  const plan = usePlan(batch.data);
  const trial = useTrial(batch.data);
  const workbench = useWorkbench();
  const actions = useOrderActions();
  const refresh = useRefreshWork();
  const notify = useToast();
  const [query, setQuery] = useState("");
  const [tab, setTab] = useState<BoardStage>("accepted");
  const [drag, setDrag] = useState<Drag | null>(null);
  const [moves, setMoves] = useState<Map<string, BoardStage>>(new Map());
  const [creating, setCreating] = useState(false);
  const [active, setActive] = useState<Set<FilterKey>>(new Set());
  const [hovered, setHovered] = useState<Stage | null>(null);
  const [flash, setFlash] = useState<BoardStage | null>(null);
  const flashTimer = useRef(0);

  function toggleFilter(key: FilterKey) {
    const group = filters.find((item) => item.key === key)!.group;
    setActive((current) => {
      const next = new Set([...current].filter((other) => other === key || filters.find((item) => item.key === other)!.group !== group));
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function focusColumn(stage: Stage) {
    if (stage === "sent") return;
    setTab(stage);
    setFlash(stage);
    window.clearTimeout(flashTimer.current);
    flashTimer.current = window.setTimeout(() => setFlash(null), 1000);
    document.getElementById(`column-${stage}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  useEffect(() => {
    if (batches.data && !working) setWorking(batches.data[0]?.id ?? null);
  }, [batches.data, working, setWorking]);

  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 220, tolerance: 8 } }),
    useSensor(KeyboardSensor, { keyboardCodes: { start: ["Space"], cancel: ["Escape"], end: ["Space", "Enter"] } }),
  );

  const { deltas, addresses } = useMemo(() => orderDeltas(batch.data, plan.data), [batch.data, plan.data]);
  const batched: CardOrder[] = useMemo(
    () =>
      pendingOrders(batch.data).map((order) => ({
        ...order,
        parcel_count: order.parcels.length,
        handed_over_count: order.parcels.filter((parcel) => parcel.handed_over_at).length,
        locked: plan.data?.locked_order_ids.includes(order.order_id) ?? false,
        changed: routeChanged(plan.data?.plan.orders.find((item) => item.order_id === order.order_id)?.assignments, order.pickup_point_id),
        trial: trial.byOrder.get(order.order_id),
      })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [batch.data, plan.data, trial.page],
  );

  const source: Record<BoardStage, CardOrder[]> = {
    accepted: accepted.data?.items ?? [],
    preparing: preparing.data?.items ?? [],
    batched,
  };

  /** Cards being moved are shown in their target column until the server answers. */
  const lists = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase("uk");
    const chosen = filters.filter((item) => active.has(item.key));
    const matches = (order: CardOrder) =>
      chosen.every((item) => item.test(order)) &&
      (!needle || [order.external_order_id, order.pickup_point_address, addresses.get(order.order_id), ...(order.items ?? []).map((line) => line.name)].some((v) => v?.toLocaleLowerCase("uk").includes(needle)));
    const result = {} as Record<BoardStage, CardOrder[]>;
    const moved: [CardOrder, BoardStage][] = [];
    for (const { stage } of columns) {
      result[stage] = source[stage].filter((order) => {
        const to = moves.get(order.order_id);
        if (to && to !== stage) moved.push([order, to]);
        return (!to || to === stage) && matches(order);
      });
    }
    for (const [order, to] of moved) if (!result[to].some((o) => o.order_id === order.order_id)) result[to].unshift(order);
    return result;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accepted.data, preparing.data, batched, moves, query, addresses, active]);

  async function move(item: Drag, to: BoardStage) {
    const reason = refusal(item, to);
    if (reason !== null) {
      if (reason) notify(reason, "error");
      return;
    }
    const { order } = item;
    setMoves((map) => new Map(map).set(order.order_id, to));
    try {
      if (to === "preparing" && item.stage === "accepted") await workbench.pack(order, "accepted");
      else if (to === "batched") await actions.addToBatch([order], working?.id ?? null);
      else if (to === "preparing" && working) await actions.returnToPreparation(order, working.id);
      await refresh();
    } finally {
      setMoves((map) => {
        const next = new Map(map);
        next.delete(order.order_id);
        return next;
      });
    }
  }

  function onDragEnd(event: DragEndEvent) {
    setDrag(null);
    if (event.over) void move(event.active.data.current as Drag, event.over.id as BoardStage);
  }

  const pendingBoxes = batched.reduce((total, order) => total + (order.parcel_count ?? 0) - (order.handed_over_count ?? 0), 0);
  const readyCount = source.preparing.filter((order) => order.ready_for_batch).length;
  const counts: Record<BoardStage, string> = {
    accepted: (accepted.data?.items.length ?? 0) + (accepted.data?.hasMore ? "+" : ""),
    preparing: (preparing.data?.items.length ?? 0) + (preparing.data?.hasMore ? "+" : ""),
    batched: String(batched.length),
  };
  const queries = { accepted, preparing };
  const everyCard = [...source.accepted, ...source.preparing, ...source.batched];
  const steps: StageStep[] = [
    { stage: "accepted", title: "Нові", count: source.accepted.length, more: accepted.data?.hasMore, note: "чекають на пакування" },
    {
      stage: "preparing",
      title: "Підготовка",
      count: source.preparing.length,
      more: preparing.data?.hasMore,
      note: `готові до партії: ${readyCount}`,
      share: source.preparing.length ? readyCount / source.preparing.length : 0,
    },
    {
      stage: "batched",
      title: "У партії",
      count: batched.length,
      note: `до передачі: ${boxes(pendingBoxes)}${batched.some((order) => order.locked) ? ` · зафіксовано ${batched.filter((order) => order.locked).length}` : ""}`,
    },
    { stage: "sent", title: "Відправлені", count: sent.data?.items.length ?? 0, more: sent.data?.hasMore, note: "передано перевізнику" },
  ];

  return (
    <div className="board-page">
      <div className="board-summary">
        <StageStrip steps={steps} selected={tab} onSelect={focusColumn} onHover={setHovered} />
        <section className="kpis" aria-label="Економія робочої партії">
          <EconomyTiles calculation={plan.data} loading={plan.isFetching} trial={batch.data ? trial : undefined} />
        </section>
      </div>

      <div className="board-toolbar">
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder="Номер, адреса або товар" aria-label="Пошук замовлень за номером, адресою або товаром" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <div className="filter-chips" role="group" aria-label="Швидкі фільтри">
          {filters.map((item) => (
            <button key={item.key} type="button" className="filter-chip" aria-pressed={active.has(item.key)} onClick={() => toggleFilter(item.key)}>
              {active.has(item.key) && <Icon name="check" size={14} />}
              {item.label}
              <span className="count">{everyCard.filter(item.test).length}</span>
            </button>
          ))}
          {active.size > 0 && (
            <button type="button" className="link-button small" onClick={() => setActive(new Set())}>
              Скинути
            </button>
          )}
        </div>
        <p className="muted small board-hint">Перетягніть картку в іншу колонку або відкрийте її, щоб вибрати дію.</p>
      </div>

      <DndContext
        sensors={sensors}
        accessibility={{ announcements, screenReaderInstructions: { draggable: "Пробіл — взяти картку, стрілки — перемістити, пробіл — покласти, Escape — скасувати. Enter — відкрити деталі." } }}
        onDragStart={(event: DragStartEvent) => setDrag(event.active.data.current as Drag)}
        onDragCancel={() => setDrag(null)}
        onDragEnd={onDragEnd}
      >
        <div className="board">
          {columns.map(({ stage, title, hint }) => {
            const loading = stage === "batched" ? batches.isPending || (working && batch.isPending) : queries[stage].isPending;
            const error = stage === "batched" ? batches.error ?? batch.error : queries[stage].error;
            return (
              <Column
                key={stage}
                stage={stage}
                title={title}
                hint={stage === "batched" && working ? batchName(working) : hint}
                count={counts[stage]}
                hidden={tab !== stage}
                drag={drag}
                spotlight={hovered === stage || undefined}
                flash={flash === stage || undefined}
                header={
                  stage === "batched" && (
                    <div className="column-tools">
                      {!!batches.data?.length && (
                        <select aria-label="Робоча партія" value={working?.id ?? ""} onChange={(e) => setWorking(e.target.value)}>
                          {batches.data.map((item) => (
                            <option key={item.id} value={item.id}>
                              {batchName(item)} · {item.order_count}
                            </option>
                          ))}
                        </select>
                      )}
                      <button type="button" className="icon-button" aria-label="Нова партія" title="Нова партія" onClick={() => setCreating(true)}>
                        <Icon name="plus" />
                      </button>
                    </div>
                  )
                }
                footer={
                  stage === "batched" &&
                  working && (
                    <Link className="column-link" to={`/batches/${working.id}`}>
                      {plan.isError
                        ? errorMessage(plan.error, "План не розраховано")
                        : trial.byOrder.size
                          ? `Записати відповіді покупців · ${trial.byOrder.size}`
                          : "План, передача й накладні"}{" "}
                      <Icon name="arrow" />
                    </Link>
                  )
                }
              >
                {loading && <p className="muted small pad">Завантажуємо…</p>}
                {error && <p className="notice error">{errorMessage(error, "Не вдалося завантажити замовлення.")}</p>}
                {!loading && !lists[stage].length && (
                  <p className="empty">
                    {query || active.size
                      ? "Збігів немає."
                      : stage === "batched"
                        ? working
                          ? "Перетягніть сюди готові замовлення."
                          : "Перетягніть сюди готове замовлення — партію буде створено."
                        : stage === "preparing"
                          ? "Перетягніть сюди нове замовлення, щоб почати пакування."
                          : "Нових замовлень немає."}
                  </p>
                )}
                <ul className="cards">
                  {lists[stage].map((order) => (
                    <OrderCard
                      key={order.order_id}
                      order={order}
                      stage={stage}
                      pending={moves.has(order.order_id)}
                      address={order.trial ? pointLines(order.trial.proposed.assignments).join(" / ") : addresses.get(order.order_id)}
                      delta={stage === "batched" && plan.data ? deltas.get(order.order_id) ?? null : undefined}
                      onOpen={() => workbench.details({ order, stage, batchId: stage === "batched" ? working?.id : undefined })}
                      onPack={() => void workbench.pack(order, stage)}
                      onHandover={() => workbench.handover(order as BatchOrder)}
                    />
                  ))}
                </ul>
                {stage !== "batched" && queries[stage].hasNextPage && (
                  <button type="button" className="button ghost wide" disabled={queries[stage].isFetchingNextPage} onClick={() => void queries[stage].fetchNextPage()}>
                    Показати ще
                  </button>
                )}
              </Column>
            );
          })}
        </div>
        <DragOverlay dropAnimation={null}>{drag && <CardBody order={drag.order} stage={drag.stage} overlay />}</DragOverlay>
      </DndContext>

      <NewBatchDialog open={creating} onClose={() => setCreating(false)} onDone={(created) => setWorking(created.id)} />
    </div>
  );
}

interface ColumnProps {
  stage: BoardStage;
  title: string;
  hint: string;
  count: string;
  hidden: boolean;
  drag: Drag | null;
  spotlight?: boolean;
  flash?: boolean;
  header?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
}

function Column({ stage, title, hint, count, hidden, drag, spotlight, flash, header, footer, children }: ColumnProps) {
  const { setNodeRef, isOver } = useDroppable({ id: stage });
  const reason = drag ? refusal(drag, stage) : "";
  const state = !drag || reason === "" ? undefined : reason === null ? "allowed" : "refused";
  return (
    <section
      ref={setNodeRef}
      id={`column-${stage}`}
      className={`column column-${stage}`}
      data-spotlight={spotlight}
      data-flash={flash}
      data-tab-hidden={hidden || undefined} data-drop={state} data-over={(isOver && state) || undefined} aria-label={title}>
      <header className="column-head">
        <div>
          <h2>
            <span className={`dot dot-${stage}`} />
            {title} <span className="count">{count}</span>
          </h2>
          <p className="muted small">{hint}</p>
        </div>
        {header}
      </header>
      <div className="column-body">
        {state === "refused" && isOver && <p className="drop-reason">{reason}</p>}
        {children}
      </div>
      {footer && <footer className="column-foot">{footer}</footer>}
    </section>
  );
}

interface CardProps {
  order: CardOrder;
  stage: BoardStage;
  pending: boolean;
  address?: string;
  delta?: number | null;
  onOpen: () => void;
  onPack: () => void;
  onHandover: () => void;
}

function OrderCard({ order, stage, pending, address, delta, onOpen, onPack, onHandover }: CardProps) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: order.order_id, data: { order, stage } satisfies Drag });
  return (
    <li
      ref={setNodeRef}
      {...attributes}
      {...listeners}
      aria-roledescription="картка замовлення"
      aria-label={`${order.external_order_id}. ${address ?? order.pickup_point_address ?? ""}`}
      className="card-item"
      data-dragging={isDragging || undefined}
      data-pending={pending || undefined}
      onClick={onOpen}
      onKeyDown={(event) => {
        listeners?.onKeyDown?.(event);
        if (event.key === "Enter" && !event.defaultPrevented) onOpen();
      }}
    >
      <CardBody order={order} stage={stage} address={address} delta={delta} onAction={stage === "batched" ? onHandover : onPack} />
    </li>
  );
}

function CardBody({ order, stage, address, delta, onAction, overlay }: Omit<CardProps, "pending" | "onOpen" | "onPack" | "onHandover"> & { onAction?: () => void; overlay?: boolean }) {
  const preparing = order as PreparingOrder;
  const status =
    stage === "preparing"
      ? preparing.ready_for_batch
        ? { text: "Готове до партії", tone: "good" }
        : { text: preparing.parcel_count ? "Потрібна вага коробок" : "Додайте коробки", tone: "warn" }
      : stage === "batched"
        ? { text: `Передано ${order.handed_over_count} з ${order.parcel_count}`, tone: "" }
        : null;
  const action = { accepted: { icon: "box", text: "Пакувати" }, preparing: { icon: "box", text: "Виміри" }, batched: { icon: "truck", text: "Передати" } }[stage];
  return (
    <div
      className="order-card"
      data-overlay={overlay || undefined}
      data-locked={order.locked || undefined}
      data-changed={(order.changed && !order.trial) || undefined}
      data-trial={order.trial ? true : undefined}
    >
      <div className="order-card-top">
        <strong className="order-number">{order.external_order_id}</strong>
        {order.locked && <LockBadge />}
        {order.trial ? (
          <span className="trial-badge">Пробний</span>
        ) : (
          order.changed && <RouteChanged initial={order.pickup_point_address} />
        )}
        {order.trial?.reason === "SAVING" ? (
          <span className={`chip ${tone(order.trial.customer_saving_kop + (order.trial.store_saving_kop ?? 0))}`} title="Економія проти поточного пункту">
            {change(order.trial.customer_saving_kop + (order.trial.store_saving_kop ?? 0))}
          </span>
        ) : delta !== undefined && (
          <span className={`chip ${tone(delta)}`} title="Різниця тарифу до початкового пункту">
            {change(delta)}
          </span>
        )}
      </div>
      <p className={`order-lines${order.items?.length ? "" : " missing"}`}>{linesSummary(order.items) || "Склад не передано"}</p>
      <p className="order-address">{address ?? order.pickup_point_address ?? "Адресу не вказано"}</p>
      <p className="order-meta">
        {[order.parcel_count ? boxes(order.parcel_count) : "", payer(order.delivery_payer), order.allow_alternatives ? "альтернативи ✓" : ""]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {(status || onAction) && (
        <div className="order-card-foot">
          {status && <span className={`status ${status.tone}`}>{status.text}</span>}
          {onAction && (
            <button
              type="button"
              className={`button small${stage === "batched" ? " secondary" : ""}`}
              onPointerDown={(event) => event.stopPropagation()}
              onKeyDown={(event) => event.stopPropagation()}
              onClick={(event) => {
                event.stopPropagation();
                onAction();
              }}
            >
              <Icon name={action.icon as "box"} size={16} /> {action.text}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
