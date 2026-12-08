import type { OrderLine } from "../api/types";
import { amount, units } from "../format";

/** The packing list: what the shop sold in this order. */
export function OrderLines({ lines }: { lines: OrderLine[] }) {
  if (!lines.length) return <p className="notice warn small">Магазин не передав склад цього замовлення. Уточніть його в системі магазину.</p>;
  const quantity = lines.reduce((total, line) => total + line.quantity, 0);
  const total = lines.reduce((sum, line) => sum + line.quantity * line.unit_price_kop, 0);
  return (
    <div className="lines">
      <ul>
        {lines.map((line, index) => (
          <li key={index}>
            <span className="line-qty">{line.quantity} ×</span>
            <span className="line-name">{line.name}</span>
            <span className="num muted">{amount(line.quantity * line.unit_price_kop)}</span>
          </li>
        ))}
      </ul>
      <p className="lines-total">
        <span>Разом: {units(quantity)}</span>
        <span className="num">{amount(total)}</span>
      </p>
    </div>
  );
}
