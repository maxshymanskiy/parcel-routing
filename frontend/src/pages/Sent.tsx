import { useState } from "react";
import { errorMessage } from "../api/client";
import { useOrders } from "../api/queries";
import { payer } from "../format";
import { Icon } from "../ui/Icon";
import { useWorkbench } from "../workbench/Workbench";

export function Sent() {
  const sent = useOrders("sent");
  const workbench = useWorkbench();
  const [query, setQuery] = useState("");
  const needle = query.trim().toLocaleLowerCase("uk");
  const items = (sent.data?.items ?? []).filter(
    (order) => !needle || [order.external_order_id, order.pickup_point_address].some((value) => value?.toLocaleLowerCase("uk").includes(needle)),
  );

  return (
    <div className="stack page">
      <div className="page-head">
        <p className="muted">Замовлення, усі коробки яких передано оператору.</p>
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder="Номер або адреса" aria-label="Пошук відправлених замовлень" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
      </div>
      {sent.isPending && <p className="muted">Завантажуємо…</p>}
      {sent.isError && <p className="notice error">{errorMessage(sent.error, "Не вдалося завантажити замовлення.")}</p>}
      {sent.data && !items.length && <p className="empty card">{needle ? "Збігів немає." : "Відправлених замовлень поки немає."}</p>}
      {items.length > 0 && (
        <div className="table-scroll card flush">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Замовлення</th>
                <th scope="col">Пункт отримання</th>
                <th scope="col">Оплата</th>
                <th scope="col">Коробки</th>
              </tr>
            </thead>
            <tbody>
              {items.map((order) => (
                <tr key={order.order_id}>
                  <td>
                    <button type="button" className="link-button" onClick={() => workbench.details({ order, stage: "sent", batchId: order.batch_id })}>
                      {order.external_order_id}
                    </button>
                  </td>
                  <td>{order.pickup_point_address ?? "—"}</td>
                  <td>{payer(order.delivery_payer)}</td>
                  <td className="num">
                    {order.handed_over_count} / {order.parcel_count}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {sent.hasNextPage && (
        <button type="button" className="button ghost" disabled={sent.isFetchingNextPage} onClick={() => void sent.fetchNextPage()}>
          Показати ще
        </button>
      )}
    </div>
  );
}
