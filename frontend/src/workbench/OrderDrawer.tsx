import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { errorMessage, request } from "../api/client";
import { useBatch, useBatches, useWorkingBatch } from "../api/queries";
import type { Contact, HandoverProgress, PackingSnapshot, PreparingOrder } from "../api/types";
import { batchName, boxes, payer, size } from "../format";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { OrderLines } from "../ui/OrderLines";
import { useToast } from "../ui/Toast";
import { useOrderActions } from "./actions";
import { useWorkbench, type Selection } from "./Workbench";

const stageNames = { accepted: "Нове", preparing: "Підготовка", batched: "У партії", sent: "Відправлене" };

export function OrderDrawer({ selection, onClose }: { selection: Selection | null; onClose: () => void }) {
  return (
    <Dialog open={!!selection} title={selection?.order.external_order_id} onClose={onClose} variant="sheet">
      {selection && <Details key={selection.order.order_id + selection.stage} selection={selection} onClose={onClose} />}
    </Dialog>
  );
}

function Details({ selection, onClose }: { selection: Selection; onClose: () => void }) {
  const { order, stage } = selection;
  const workbench = useWorkbench();
  const actions = useOrderActions();
  const notify = useToast();
  const [workingId] = useWorkingBatch();
  const batches = useBatches();
  const batchId = selection.batchId ?? (stage === "batched" ? workingId : null);
  const batch = useBatch(stage === "batched" || stage === "sent" ? batchId : null);
  const target = batches.data?.find((item) => item.id === workingId);
  const [contact, setContact] = useState<Contact | null>(null);
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);

  const parcels = useQuery({
    queryKey: ["parcels", order.order_id],
    enabled: stage === "preparing",
    gcTime: 0,
    queryFn: () => request<PackingSnapshot>(`/orders/${order.order_id}/parcels`),
  });
  const entry = batch.data?.orders.find((item) => item.order_id === order.order_id);
  const items = stage === "preparing" ? parcels.data?.parcels : entry?.parcels;
  const pending = entry?.parcels.filter((parcel) => !parcel.handed_over_at) ?? [];
  const handed = (entry?.parcels.length ?? 0) - pending.length;
  const ready = (order as PreparingOrder).ready_for_batch;

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
    } finally {
      setBusy(false);
    }
  }

  async function showContact() {
    try {
      setContact(await request<Contact>(`/orders/${order.order_id}/contact`));
    } catch (error) {
      notify(errorMessage(error, "Не вдалося завантажити контакт."), "error");
    }
  }

  async function handover() {
    try {
      const progress = await request<HandoverProgress>(`/orders/${order.order_id}/handover`, "POST", { parcel_ids: picked });
      notify(`Передано ${progress.handed_over_count} з ${boxes(progress.parcel_count)}.`, "success");
      setPicked([]);
      actions.settle();
      if (progress.is_complete) onClose();
    } catch (error) {
      notify(errorMessage(error, "Не вдалося зберегти передачу."), "error");
    }
  }

  return (
    <div className="stack drawer">
      <div className="drawer-tags">
        <span className={`badge stage-${stage}`}>{stageNames[stage]}</span>
        <span className="badge">{payer(order.delivery_payer)}</span>
        <span className="badge">{order.allow_alternatives ? "Альтернативи дозволено" : "Лише початковий пункт"}</span>
      </div>

      <section className="stack tight">
        <h3 className="label">Що зібрати</h3>
        <OrderLines lines={order.items ?? []} />
      </section>

      <section className="stack tight">
        <h3 className="label">Пункт отримання</h3>
        <p>
          <Icon name="pin" /> {order.pickup_point_address ?? "Адресу не вказано"}
        </p>
      </section>

      <section className="stack tight">
        <h3 className="label">Покупець</h3>
        {contact ? (
          <p className="contact">
            <strong>{contact.name}</strong>
            <a href={`tel:${contact.phone}`}>
              <Icon name="phone" /> {contact.phone}
            </a>
          </p>
        ) : (
          <button type="button" className="button ghost start" onClick={() => void showContact()}>
            <Icon name="phone" /> Показати контакт
          </button>
        )}
      </section>

      {stage !== "accepted" && (
        <section className="stack tight">
          <h3 className="label">Коробки</h3>
          {!items?.length ? (
            <p className="muted small">{parcels.isPending && stage === "preparing" ? "Завантажуємо…" : "Коробок ще немає."}</p>
          ) : (
            <ul className="parcel-list">
              {items.map((parcel) => {
                const sent = "handed_over_at" in parcel && !!parcel.handed_over_at;
                const canPick = stage === "batched" && !sent;
                return (
                  <li key={parcel.id}>
                    {canPick ? (
                      <label className="check">
                        <input
                          type="checkbox"
                          checked={picked.includes(parcel.id)}
                          onChange={(event) =>
                            setPicked((ids) => (event.target.checked ? [...ids, parcel.id] : ids.filter((id) => id !== parcel.id)))
                          }
                        />
                        <span>№{parcel.number}</span>
                      </label>
                    ) : (
                      <span>№{parcel.number}</span>
                    )}
                    <span className="muted">
                      {[parcel.weight_g == null ? "вага —" : `${parcel.weight_g / 1000} кг`, size(parcel)].filter(Boolean).join(" · ")}
                    </span>
                    {sent && <span className="badge good">Передано</span>}
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      )}

      <footer className="drawer-actions">
        {stage === "accepted" && (
          <button type="button" className="button" disabled={busy} onClick={() => run(() => workbench.pack(order, stage))}>
            <Icon name="box" /> Почати пакування
          </button>
        )}
        {stage === "preparing" && (
          <>
            <button type="button" className="button secondary" disabled={busy} onClick={() => run(() => workbench.pack(order, stage))}>
              <Icon name="box" /> Виміри коробок
            </button>
            <button
              type="button"
              className="button"
              disabled={busy || !ready}
              title={ready ? undefined : "Збережіть вагу кожної коробки"}
              onClick={() => run(async () => (await actions.addToBatch([order], workingId && target ? workingId : null)) && onClose())}
            >
              <Icon name="layers" /> {target ? `До партії: ${batchName(target, batches.data)}` : "Створити партію"}
            </button>
            {!ready && <p className="muted small">Щоб додати до партії, збережіть вагу кожної коробки.</p>}
          </>
        )}
        {stage === "batched" && entry && batch.data && (
          <>
            {picked.length > 0 && (
              <button type="button" className="button" disabled={busy} onClick={() => run(handover)}>
                <Icon name="check" /> Передано оператору: {picked.length}
              </button>
            )}
            {!picked.length && pending.length > 0 && <p className="muted small">Позначте коробки, які передали оператору.</p>}
            <button type="button" className="button secondary" onClick={() => workbench.compare(batch.data!, order.order_id)}>
              <Icon name="pin" /> Пункти на карті
            </button>
            {handed === 0 && (
              <button
                type="button"
                className="button ghost"
                disabled={busy}
                onClick={() => run(async () => (await actions.returnToPreparation(order, batch.data!.id)) && onClose())}
              >
                <Icon name="back" /> Повернути на підготовку
              </button>
            )}
            <Link className="button ghost" to={`/batches/${batch.data.id}`} onClick={onClose}>
              Відкрити партію <Icon name="arrow" />
            </Link>
          </>
        )}
      </footer>
    </div>
  );
}
