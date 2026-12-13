import { useState } from "react";
import { Link } from "react-router";
import { errorMessage } from "../api/client";
import { useOrders } from "../api/queries";
import type { SentOrder } from "../api/types";
import { amount, batchName, boxes, carrier, days, payer, size, when } from "../format";
import { Icon } from "../ui/Icon";
import { RouteChanged } from "../ui/RouteChanged";
import { useWorkbench } from "../workbench/Workbench";

const sentAt = (order: SentOrder) => order.parcels.reduce((last, box) => (box.handed_over_at > last ? box.handed_over_at : last), "");

export function Sent() {
  const sent = useOrders("sent");
  const [query, setQuery] = useState("");
  const needle = query.trim().toLocaleLowerCase("uk");
  const items = (sent.data?.items ?? []).filter(
    (order) =>
      !needle ||
      [order.external_order_id, order.pickup_point_address, `№${order.batch_number}`, ...order.parcels.map((box) => box.point_address)].some((value) =>
        value?.toLocaleLowerCase("uk").includes(needle),
      ),
  );

  return (
    <div className="stack page">
      <div className="page-head">
        <p className="muted">Замовлення, усі коробки яких передано перевізнику. Найновіші — вгорі.</p>
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder="Номер, адреса або №партії" aria-label="Пошук відправлених замовлень" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
      </div>
      {sent.isPending && <p className="muted">Завантажуємо…</p>}
      {sent.isError && <p className="notice error">{errorMessage(sent.error, "Не вдалося завантажити замовлення.")}</p>}
      {sent.data && !items.length && <p className="empty card">{needle ? "Збігів немає." : "Відправлених замовлень поки немає."}</p>}
      <ul className="plan-list">
        {items.map((order) => (
          <SentCard key={order.order_id} order={order} />
        ))}
      </ul>
      {sent.hasNextPage && (
        <button type="button" className="button ghost" disabled={sent.isFetchingNextPage} onClick={() => void sent.fetchNextPage()}>
          Показати ще
        </button>
      )}
    </div>
  );
}

function SentCard({ order }: { order: SentOrder }) {
  const workbench = useWorkbench();
  return (
    <li className="card plan-card" data-changed={order.route_changed || undefined}>
      <div className="plan-card-head">
        <button type="button" className="link-button order-number" onClick={() => workbench.details({ order, stage: "sent", batchId: order.batch_id })}>
          {order.external_order_id}
        </button>
        {order.route_changed && <RouteChanged initial={order.pickup_point_address} />}
        <span className="badge good">
          <Icon name="truck" size={13} /> Відправлено
        </span>
        <span className="batch-field">
          <span className="muted">Партія</span>
          <Link to={`/batches/${order.batch_id}`}>{batchName({ number: order.batch_number, created_at: order.batch_created_at }).replace(/^Партія /, "")}</Link>
        </span>
      </div>
      <p className="muted small">
        {payer(order.delivery_payer)} · {boxes(order.parcels.length)} · передано {when(sentAt(order))}
        {order.route_changed ? ` · покупець обирав: ${order.pickup_point_address ?? "адресу не вказано"}` : ""}
      </p>
      <div className="table-scroll">
        <table className="table assignments">
          <thead>
            <tr>
              <th scope="col">Коробка</th>
              <th scope="col">Пункт</th>
              <th scope="col">Виміри</th>
              <th scope="col">Тариф</th>
              <th scope="col">Передано</th>
            </tr>
          </thead>
          <tbody>
            {order.parcels.map((box) => (
              <tr key={box.id}>
                <td>№{box.number}</td>
                <td>
                  {box.carrier_code ? `${carrier(box.carrier_code)} · ` : ""}
                  {box.point_address ?? "адресу не вказано"}
                </td>
                <td>{[box.weight_g == null ? "" : `${box.weight_g / 1000} кг`, size(box)].filter(Boolean).join(" · ") || "—"}</td>
                <td className="num">
                  {box.price_kop == null ? "—" : amount(box.price_kop)}
                  {box.days != null && <small className="muted"> · {days(box.days)}</small>}
                </td>
                <td className="num">{when(box.handed_over_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </li>
  );
}
