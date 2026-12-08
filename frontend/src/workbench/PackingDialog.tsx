import { useEffect, useState, type FormEvent } from "react";
import { ApiError, errorMessage, request } from "../api/client";
import type { OrderBase, PackingSnapshot, Parcel } from "../api/types";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { OrderLines } from "../ui/OrderLines";
import { useToast } from "../ui/Toast";
import { templateLabel, useBoxTemplates, type BoxTemplate } from "./boxTemplates";

const sides = [
  { name: "length", label: "Довжина" },
  { name: "width", label: "Ширина" },
  { name: "height", label: "Висота" },
] as const;
type Side = (typeof sides)[number]["name"];

/** "none" keeps the box without sides, "custom" shows the three inputs, any other value is a template id. */
type Row = { key: string; id?: string; weight: string; size: string } & Record<Side, string>;

let rowKey = 0;
const text = (mm: number | null) => (mm == null ? "" : String(mm / 10));
const number = (value: string) => Number(value.replace(",", "."));

function toRow(templates: BoxTemplate[], parcel?: Parcel): Row {
  const row: Row = { key: String(++rowKey), id: parcel?.id, weight: parcel?.weight_g == null ? "" : String(parcel.weight_g / 1000), size: "none", length: "", width: "", height: "" };
  if (parcel && parcel.length_mm != null && parcel.width_mm != null && parcel.height_mm != null) {
    const match = templates.find((t) => t.length_cm * 10 === parcel.length_mm && t.width_cm * 10 === parcel.width_mm && t.height_cm * 10 === parcel.height_mm);
    Object.assign(row, { size: match?.id ?? "custom", length: text(parcel.length_mm), width: text(parcel.width_mm), height: text(parcel.height_mm) });
  }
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
  const { templates, add, remove } = useBoxTemplates();
  const [rows, setRows] = useState<Row[]>([]);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [naming, setNaming] = useState<{ key: string; name: string } | null>(null);

  useEffect(() => {
    if (!snapshot) return;
    setRevision(snapshot.packing_revision);
    setRows(snapshot.parcels.length ? snapshot.parcels.map((parcel) => toRow(templates, parcel)) : [toRow(templates)]);
    setError("");
    setNaming(null);
    // Templates only label existing sides; changing them must not reset the form.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [snapshot]);

  function edit(key: string, patch: Partial<Row>) {
    setRows((items) => items.map((row) => (row.key === key ? { ...row, ...patch } : row)));
  }

  function chooseSize(row: Row, size: string) {
    const template = templates.find((t) => t.id === size);
    edit(row.key, template ? { size, length: String(template.length_cm), width: String(template.width_cm), height: String(template.height_cm) } : { size });
  }

  /** A new box repeats the previous box's size: shops usually ship several boxes of one kind. */
  function addBox() {
    const last = rows.at(-1);
    setRows((items) => [...items, { ...toRow(templates), ...(last && { size: last.size, length: last.length, width: last.width, height: last.height }) }]);
  }

  function saveTemplate(row: Row, name: string) {
    const values = sides.map(({ name: side }) => number(row[side]));
    if (!name.trim() || values.some((value) => !(value > 0))) return;
    add({ name: name.trim(), length_cm: values[0], width_cm: values[1], height_cm: values[2] });
    setNaming(null);
    notify(`Шаблон «${name.trim()}» збережено в цьому браузері.`, "success");
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!order) return;
    const partial = rows.findIndex((row) => row.size === "custom" && sides.some(({ name }) => !row[name]) && sides.some(({ name }) => row[name]));
    if (partial >= 0) {
      setError(`Коробка ${partial + 1}: вкажіть усі три розміри або виберіть «Без габаритів».`);
      return;
    }
    const parcels = rows.map((row) => {
      const withSides = row.size !== "none" && sides.every(({ name }) => row[name]);
      const mm = (side: Side) => (withSides ? Math.round(number(row[side]) * 10) : null);
      return {
        ...(row.id ? { id: row.id } : {}),
        weight_g: row.weight === "" ? null : Math.round(number(row.weight) * 1000),
        length_mm: mm("length"),
        width_mm: mm("width"),
        height_mm: mm("height"),
      };
    });
    setSaving(true);
    setError("");
    try {
      const saved = await request<PackingSnapshot>(`/orders/${order.order_id}/parcels`, "PUT", { packing_revision: revision, parcels });
      const ready = saved.parcels.length > 0 && saved.parcels.every((parcel) => parcel.weight_g != null);
      notify(ready ? `${order.external_order_id}: виміри збережено, готове до партії.` : `${order.external_order_id}: збережено. Для партії бракує ваги.`, ready ? "success" : "info");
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
        <p className="muted small">Для партії потрібна вага кожної коробки разом з упаковкою. Розмір необов’язковий — додайте його, якщо послуга перевізника рахує за габаритами.</p>
        {rows.map((row, index) => (
          <fieldset key={row.key} className="box-row">
            <legend>Коробка {index + 1}</legend>
            <label className="box-weight">
              Вага, кг
              <input type="number" inputMode="decimal" min={0.001} step={0.001} max={2147483} value={row.weight} placeholder="напр. 1,2" onChange={(event) => edit(row.key, { weight: event.target.value })} />
            </label>
            <label className="box-size">
              Розмір
              <select value={row.size} onChange={(event) => chooseSize(row, event.target.value)}>
                <option value="none">Без габаритів</option>
                {templates.map((template) => (
                  <option key={template.id} value={template.id}>
                    {templateLabel(template)}
                  </option>
                ))}
                <option value="custom">Свої розміри…</option>
              </select>
            </label>
            <button type="button" className="icon-button" aria-label={`Вилучити коробку ${index + 1}`} onClick={() => setRows((items) => items.filter((item) => item.key !== row.key))}>
              <Icon name="close" />
            </button>
            {row.size === "custom" && (
              <div className="box-sides">
                {sides.map((side) => (
                  <label key={side.name}>
                    {side.label}, см
                    <input type="number" inputMode="decimal" min={0.1} step={0.1} max={214748364} value={row[side.name]} onChange={(event) => edit(row.key, { [side.name]: event.target.value })} />
                  </label>
                ))}
                {naming?.key === row.key ? (
                  <span className="template-name">
                    <input
                      autoFocus
                      aria-label="Назва шаблону"
                      placeholder="Назва шаблону"
                      maxLength={40}
                      value={naming.name}
                      onChange={(event) => setNaming({ key: row.key, name: event.target.value })}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") {
                          event.preventDefault();
                          saveTemplate(row, naming.name);
                        }
                      }}
                    />
                    <button type="button" className="button small" onClick={() => saveTemplate(row, naming.name)}>
                      Зберегти
                    </button>
                  </span>
                ) : (
                  <button type="button" className="button ghost small" disabled={sides.some(({ name }) => !(number(row[name]) > 0))} onClick={() => setNaming({ key: row.key, name: "" })}>
                    <Icon name="plus" size={14} /> Як шаблон
                  </button>
                )}
              </div>
            )}
          </fieldset>
        ))}
        {!rows.length && <p className="empty">Додайте щонайменше одну коробку.</p>}
        {templates.length > 0 && (
          <details className="templates">
            <summary>Шаблони коробок · {templates.length}</summary>
            <ul>
              {templates.map((template) => (
                <li key={template.id}>
                  <span>{templateLabel(template)}</span>
                  <button type="button" className="icon-button" aria-label={`Видалити шаблон ${template.name}`} onClick={() => remove(template.id)}>
                    <Icon name="close" size={16} />
                  </button>
                </li>
              ))}
            </ul>
            <p className="muted small">Шаблони зберігаються в цьому браузері. Новий шаблон створіть із «Свої розміри…».</p>
          </details>
        )}
        {error && (
          <p className="notice error" role="alert">
            {error}
          </p>
        )}
      </form>
    </Dialog>
  );
}
