import { useEffect, useState, type FormEvent } from "react";
import { ApiError, errorMessage, request } from "../api/client";
import type { Measurements, OrderBase, PackingSnapshot } from "../api/types";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { OrderLines } from "../ui/OrderLines";
import { useToast } from "../ui/Toast";

const fields = [
  { name: "weight_g", label: "Вага, кг", scale: 1000 },
  { name: "length_mm", label: "Довжина, см", scale: 10 },
  { name: "width_mm", label: "Ширина, см", scale: 10 },
  { name: "height_mm", label: "Висота, см", scale: 10 },
] as const;

type Row = { key: string; id?: string } & Record<keyof Measurements, string>;

let rowKey = 0;
function toRow(parcel: Partial<Measurements> & { id?: string } = {}): Row {
  const row = { key: String(++rowKey), id: parcel.id } as Row;
  for (const { name, scale } of fields) row[name] = parcel[name] == null ? "" : String(parcel[name]! / scale);
  return row;
}

interface Props {
  order: OrderBase | null;
  snapshot: PackingSnapshot | null;
  onClose: () => void;
  onSaved: () => void;
}

export function PackingDialog({ order, snapshot, onClose, onSaved }: Props) {
  const notify = useToast();
  const [rows, setRows] = useState<Row[]>([]);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!snapshot) return;
    setRevision(snapshot.packing_revision);
    setRows(snapshot.parcels.length ? snapshot.parcels.map(toRow) : [toRow()]);
    setError("");
  }, [snapshot]);

  function edit(key: string, name: keyof Measurements, value: string) {
    setRows((items) => items.map((row) => (row.key === key ? { ...row, [name]: value } : row)));
  }

  /** A new box repeats the previous box's sides: shops usually ship several boxes of one size. */
  function addBox() {
    const last = rows.at(-1);
    setRows((items) => [...items, { ...toRow(), ...(last && { length_mm: last.length_mm, width_mm: last.width_mm, height_mm: last.height_mm }) }]);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!order) return;
    const parcels = rows.map((row) => {
      const parcel: Record<string, unknown> = row.id ? { id: row.id } : {};
      for (const { name, scale } of fields) parcel[name] = row[name] === "" ? null : Math.round(Number(row[name].replace(",", ".")) * scale);
      return parcel;
    });
    setSaving(true);
    setError("");
    try {
      const saved = await request<PackingSnapshot>(`/orders/${order.order_id}/parcels`, "PUT", { packing_revision: revision, parcels });
      const ready = saved.parcels.length > 0 && saved.parcels.every((parcel) => parcel.weight_g != null);
      notify(ready ? `${order.external_order_id}: виміри збережено, готове до партії.` : `${order.external_order_id}: виміри збережено.`, "success");
      onSaved();
      onClose();
    } catch (failure) {
      setError(
        failure instanceof ApiError && failure.status === 409 && failure.detail !== "PACKING_REVISION_CONFLICT"
          ? "Замовлення вже недоступне для підготовки."
          : errorMessage(failure, "Не вдалося зберегти виміри. Перевірте значення й повторіть."),
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={!!order && !!snapshot}
      title={<>Пакування · {order?.external_order_id}</>}
      onClose={onClose}
      busy={saving}
      footer={
        <>
          <button type="button" className="button ghost" onClick={addBox} disabled={saving}>
            <Icon name="plus" /> Коробка
          </button>
          <span className="spacer" />
          <button type="button" className="button secondary" onClick={onClose} disabled={saving}>
            Скасувати
          </button>
          <button type="submit" form="packing-form" className="button" disabled={saving}>
            {saving ? "Зберігаємо…" : "Зберегти"}
          </button>
        </>
      }
    >
      <form id="packing-form" className="stack" onSubmit={save}>
        <details className="packing-lines" open>
          <summary>Що зібрати</summary>
          <OrderLines lines={order?.items ?? []} />
        </details>
        <p className="muted small">Для партії потрібна вага кожної коробки. Розміри покращують розрахунок тарифу.</p>
        {rows.map((row, index) => (
          <fieldset key={row.key} className="box-row">
            <legend>Коробка {index + 1}</legend>
            {fields.map((field) => (
              <label key={field.name}>
                {field.label}
                <input
                  type="number"
                  inputMode="decimal"
                  min={1 / field.scale}
                  step={1 / field.scale}
                  max={2147483647 / field.scale}
                  value={row[field.name]}
                  onChange={(event) => edit(row.key, field.name, event.target.value)}
                />
              </label>
            ))}
            <button
              type="button"
              className="icon-button"
              aria-label={`Вилучити коробку ${index + 1}`}
              onClick={() => setRows((items) => items.filter((item) => item.key !== row.key))}
            >
              <Icon name="close" />
            </button>
          </fieldset>
        ))}
        {!rows.length && <p className="empty">Додайте щонайменше одну коробку.</p>}
        {error && (
          <p className="notice error" role="alert">
            {error}
          </p>
        )}
      </form>
    </Dialog>
  );
}
