import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { errorMessage } from "../api/client";
import { useBatches, useWorkingBatch } from "../api/queries";
import { batchName, orders, strategies, when } from "../format";
import { Icon } from "../ui/Icon";
import { NewBatchDialog } from "../workbench/NewBatchDialog";

export function Batches() {
  const batches = useBatches();
  const [workingId, setWorking] = useWorkingBatch();
  const [creating, setCreating] = useState(false);
  const navigate = useNavigate();

  return (
    <div className="stack page">
      <div className="page-head">
        <p className="muted">Відкриті партії магазину. Робоча партія показується на дошці в колонці «У партії».</p>
        <button type="button" className="button" onClick={() => setCreating(true)}>
          <Icon name="plus" /> Нова партія
        </button>
      </div>
      {batches.isPending && <p className="muted">Завантажуємо партії…</p>}
      {batches.isError && <p className="notice error">{errorMessage(batches.error, "Не вдалося завантажити партії.")}</p>}
      {batches.data && !batches.data.length && (
        <p className="empty card">Відкритих партій немає. Створіть партію або перетягніть готове замовлення в колонку «У партії» на дошці.</p>
      )}
      <ul className="batch-grid">
        {batches.data?.map((batch) => (
          <li key={batch.id}>
            <Link className="card batch-card" to={`/batches/${batch.id}`}>
              <span className="batch-card-top">
                <strong>{batchName(batch, batches.data)}</strong>
                {batch.id === workingId && <span className="badge good">Робоча</span>}
              </span>
              <span className="batch-card-value">{orders(batch.order_count)}</span>
              <span className="muted small">
                {strategies[batch.strategy]} · створено {when(batch.created_at)}
              </span>
            </Link>
          </li>
        ))}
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
