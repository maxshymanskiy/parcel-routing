import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { errorMessage } from "../api/client";
import { useBatches, useWorkingBatch } from "../api/queries";
import { batchName, boxes, orders, strategies, when } from "../format";
import { Icon } from "../ui/Icon";
import { NewBatchDialog } from "../workbench/NewBatchDialog";

export function Batches() {
  const batches = useBatches();
  const [workingId, setWorking] = useWorkingBatch();
  const [creating, setCreating] = useState(false);
  const navigate = useNavigate();
  const list = batches.data ?? [];
  const totals = list.reduce(
    (sum, batch) => ({
      orders: sum.orders + batch.order_count,
      waiting: sum.waiting + batch.parcel_count - batch.handed_over_count,
      locked: sum.locked + batch.locked_count,
    }),
    { orders: 0, waiting: 0, locked: 0 },
  );

  return (
    <div className="stack page">
      <div className="page-head">
        <div className="stack tight">
          <p className="muted">Відкриті партії магазину. Робоча партія показується на дошці в колонці «У партії».</p>
          {list.length > 0 && (
            <p className="small">
              {orders(totals.orders)} · {boxes(totals.waiting)} чекають на перевізника · зафіксовано маршрутів: {totals.locked}
            </p>
          )}
        </div>
        <button type="button" className="button" onClick={() => setCreating(true)}>
          <Icon name="plus" /> Нова партія
        </button>
      </div>
      {batches.isPending && <p className="muted">Завантажуємо партії…</p>}
      {batches.isError && <p className="notice error">{errorMessage(batches.error, "Не вдалося завантажити партії.")}</p>}
      {batches.data && !list.length && (
        <div className="empty-state card">
          <Icon name="layers" size={32} />
          <h3>Відкритих партій немає</h3>
          <p className="muted">Створіть партію з готових замовлень або перетягніть готове замовлення в колонку «У партії» на дошці.</p>
          <div className="actions center">
            <button type="button" className="button" onClick={() => setCreating(true)}>
              <Icon name="plus" /> Нова партія
            </button>
            <Link className="button secondary" to="/">
              До дошки
            </Link>
          </div>
        </div>
      )}
      <ul className="batch-grid">
        {list.map((batch) => {
          const waiting = batch.parcel_count - batch.handed_over_count;
          const share = batch.parcel_count ? Math.round((batch.handed_over_count / batch.parcel_count) * 100) : 0;
          return (
            <li key={batch.id} className="card batch-card" data-working={batch.id === workingId || undefined}>
              <div className="batch-card-top">
                <Link className="batch-card-title" to={`/batches/${batch.id}`}>
                  {batchName(batch, list)}
                </Link>
                {batch.id === workingId ? (
                  <span className="badge good">Робоча</span>
                ) : (
                  <button type="button" className="button ghost small" onClick={() => setWorking(batch.id)}>
                    Зробити робочою
                  </button>
                )}
              </div>
              <p className="muted small">
                {strategies[batch.strategy]} · створено {when(batch.created_at)}
              </p>
              <dl className="batch-stats">
                <div>
                  <dt>Замовлення</dt>
                  <dd>{batch.order_count}</dd>
                </div>
                <div>
                  <dt>Чекають</dt>
                  <dd>{boxes(waiting)}</dd>
                </div>
                <div>
                  <dt>Зафіксовано</dt>
                  <dd>
                    {batch.locked_count} з {batch.order_count}
                  </dd>
                </div>
              </dl>
              <div className="progress" role="img" aria-label={`Передано ${batch.handed_over_count} з ${boxes(batch.parcel_count)}`}>
                <span style={{ width: `${share}%` }} />
              </div>
              <div className="batch-card-foot">
                <span className="muted small">
                  Передано {batch.handed_over_count} з {boxes(batch.parcel_count)}
                </span>
                <Link className="button secondary small" to={`/batches/${batch.id}`}>
                  План і передача <Icon name="arrow" size={16} />
                </Link>
              </div>
            </li>
          );
        })}
      </ul>
      <NewBatchDialog
        open={creating}
        onClose={() => setCreating(false)}
        onDone={(batch) => {
          setWorking(batch.id);
          navigate(`/batches/${batch.id}`);
        }}
      />
    </div>
  );
}
