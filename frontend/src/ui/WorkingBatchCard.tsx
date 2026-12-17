import { Link } from "react-router";
import { useBatches, useWorkingBatch } from "../api/queries";
import { batchName, boxes, orders } from "../format";
import { Icon } from "./Icon";
import { ProgressRing } from "./ProgressRing";

/** Sidebar shortcut to the batch the board works with and how far its handover has gone. */
export function WorkingBatchCard() {
  const batches = useBatches();
  const [workingId] = useWorkingBatch();
  if (!batches.data) return null;
  const batch = batches.data.find((item) => item.id === workingId) ?? batches.data[0];
  if (!batch) {
    return (
      <Link className="side-batch empty" to="/batches" title="Відкритих партій немає">
        <Icon name="layers" />
        <span className="side-batch-text">
          <small>Робоча партія</small>
          <strong>Відкритих партій немає</strong>
        </span>
      </Link>
    );
  }
  const waiting = batch.parcel_count - batch.handed_over_count;
  return (
    <Link className="side-batch" to={`/batches/${batch.id}`} title={`${batchName(batch)}: план і передача`}>
      <ProgressRing value={batch.handed_over_count} total={batch.parcel_count} size={46} label={`Передано ${batch.handed_over_count} з ${boxes(batch.parcel_count)}`} />
      <span className="side-batch-text">
        <small>Робоча партія</small>
        <strong>{batchName(batch)}</strong>
        <small>
          {orders(batch.order_count)} · {waiting ? `чекають ${boxes(waiting)}` : "усе передано"}
        </small>
      </span>
    </Link>
  );
}
