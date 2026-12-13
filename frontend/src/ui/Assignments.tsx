import type { Assignment } from "../api/types";
import { amount, carrier, days, size } from "../format";

export function Assignments({ rows }: { rows: Assignment[] }) {
  if (!rows.length) return <p className="muted small">Призначень поки немає.</p>;
  return (
    <div className="table-scroll">
      <table className="table assignments">
        <thead>
          <tr>
            <th scope="col">Коробка</th>
            <th scope="col">Пункт</th>
            <th scope="col">Виміри</th>
            <th scope="col">Тариф</th>
            <th scope="col">Строк</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((box) => (
            <tr key={box.parcel_id + box.point_id}>
              <td>№{box.number}</td>
              <td>
                {carrier(box.carrier_code)} · {box.point_address ?? "адресу не вказано"}
                {box.distance_m ? <small className="muted"> · {box.distance_m} м</small> : null}
              </td>
              <td>{[box.weight_g == null ? "" : `${box.weight_g / 1000} кг`, size(box)].filter(Boolean).join(" · ") || "—"}</td>
              <td className="num">
                {amount(box.price_kop)} <small className="muted">{box.category}</small>
              </td>
              <td>{days(box.days)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
