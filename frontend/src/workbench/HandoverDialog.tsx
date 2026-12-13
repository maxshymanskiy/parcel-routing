import { useState } from "react";
import { useNavigate } from "react-router";
import { errorMessage, request } from "../api/client";
import type { BatchOrder, HandoverProgress } from "../api/types";
import { boxes, size } from "../format";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { useToast } from "../ui/Toast";
import { useOrderActions } from "./actions";

/** Confirms which boxes the carrier took; the mark cannot be undone, so every box is listed. */
export function HandoverDialog({ order, onClose }: { order: BatchOrder | null; onClose: () => void }) {
  return (
    <Dialog open={!!order} title={<>Передача перевізнику · {order?.external_order_id}</>} onClose={onClose}>
      {order && <HandoverForm key={order.order_id} order={order} onClose={onClose} />}
    </Dialog>
  );
}

function HandoverForm({ order, onClose }: { order: BatchOrder; onClose: () => void }) {
  const notify = useToast();
  const { settle } = useOrderActions();
  const pending = order.parcels.filter((parcel) => !parcel.handed_over_at);
  const [picked, setPicked] = useState<string[]>(pending.map((parcel) => parcel.id));
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  async function confirm() {
    setBusy(true);
    try {
      const progress = await request<HandoverProgress>(`/orders/${order.order_id}/handover`, "POST", { parcel_ids: picked });
      notify(
        progress.batch_closed
          ? "Усі коробки партії передано. Партію закрито, замовлення — у «Відправлених»."
          : progress.is_complete
            ? `${order.external_order_id}: усі коробки передано. Замовлення у «Відправлених».`
            : `${order.external_order_id}: передано ${progress.handed_over_count} з ${boxes(progress.parcel_count)}.`,
        "success",
      );
      onClose();
      if (progress.batch_closed) navigate("/sent");
    } catch (error) {
      notify(errorMessage(error, "Не вдалося зберегти передачу."), "error");
    } finally {
      settle();
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <p className="muted small">Позначте коробки, які забрав перевізник. Передані коробки виходять із розрахунку партії, позначку не можна скасувати.</p>
      <div className="check-list">
        {order.parcels.map((parcel) => {
          const done = !!parcel.handed_over_at;
          return (
            <label key={parcel.id} className="check-row">
              <input
                type="checkbox"
                disabled={done || busy}
                checked={done || picked.includes(parcel.id)}
                onChange={(event) => setPicked((ids) => (event.target.checked ? [...ids, parcel.id] : ids.filter((id) => id !== parcel.id)))}
              />
              <span>
                <strong>Коробка №{parcel.number}</strong>
                <small className="muted">{[parcel.weight_g == null ? "" : `${parcel.weight_g / 1000} кг`, size(parcel)].filter(Boolean).join(" · ")}</small>
              </span>
              {done && <span className="badge good">Уже передано</span>}
            </label>
          );
        })}
      </div>
      <div className="actions end">
        <button type="button" className="button secondary" disabled={busy} onClick={onClose}>
          Скасувати
        </button>
        <button type="button" className="button" disabled={busy || !picked.length} onClick={() => void confirm()}>
          <Icon name="truck" /> {busy ? "Зберігаємо…" : `Передано: ${boxes(picked.length)}`}
        </button>
      </div>
    </div>
  );
}
