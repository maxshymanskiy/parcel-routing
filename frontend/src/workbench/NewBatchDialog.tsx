import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { allPreparing } from "../api/queries";
import type { Batch } from "../api/types";
import { Dialog } from "../ui/Dialog";
import { useOrderActions } from "./actions";

interface Props {
  open: boolean;
  /** Adds to this batch; creates a new one when absent. */
  batch?: Batch | null;
  onClose: () => void;
  onDone?: (batch: Batch) => void;
}

export function NewBatchDialog({ open, batch, onClose, onDone }: Props) {
  const { addToBatch } = useOrderActions();
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const orders = useQuery({ queryKey: ["orders", "preparing", "all"], enabled: open, gcTime: 0, queryFn: allPreparing });
  const ready = orders.data?.filter((order) => order.ready_for_batch) ?? [];
  const waiting = orders.data?.filter((order) => !order.ready_for_batch) ?? [];

  function close() {
    setPicked([]);
    onClose();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    const result = await addToBatch(ready.filter((order) => picked.includes(order.order_id)), batch?.id ?? null);
    setBusy(false);
    if (result) {
      close();
      onDone?.(result);
    }
  }

  return (
    <Dialog
      open={open}
      title={batch ? "Додати до партії" : "Нова партія"}
      onClose={close}
      busy={busy}
      footer={
        <>
          {ready.length > 0 && (
            <button type="button" className="button ghost" onClick={() => setPicked(picked.length === ready.length ? [] : ready.map((o) => o.order_id))}>
              {picked.length === ready.length ? "Зняти всі" : "Вибрати всі"}
            </button>
          )}
          <span className="spacer" />
          <button type="button" className="button secondary" onClick={close} disabled={busy}>
            Скасувати
          </button>
          <button type="submit" form="batch-form" className="button" disabled={busy || !picked.length}>
            {batch ? "Додати" : "Створити"} {picked.length ? `(${picked.length})` : ""}
          </button>
        </>
      }
    >
      <form id="batch-form" className="stack" onSubmit={submit}>
        {orders.isPending && <p className="muted">Завантажуємо підготовлені замовлення…</p>}
        {orders.data && !ready.length && <p className="empty">Немає готових замовлень. Збережіть вагу кожної коробки в підготовці.</p>}
        <div className="check-list">
          {ready.map((order) => (
            <label key={order.order_id} className="check-row">
              <input
                type="checkbox"
                checked={picked.includes(order.order_id)}
                onChange={(event) =>
                  setPicked((ids) => (event.target.checked ? [...ids, order.order_id] : ids.filter((id) => id !== order.order_id)))
                }
              />
              <span>
                <strong>{order.external_order_id}</strong>
                <small className="muted">{order.pickup_point_address}</small>
              </span>
            </label>
          ))}
        </div>
        {waiting.length > 0 && (
          <p className="muted small">
            Ще {waiting.length} в підготовці без вимірів: {waiting.map((order) => order.external_order_id).join(", ")}.
          </p>
        )}
      </form>
    </Dialog>
  );
}
