import { Icon } from "./Icon";

/** The same lock mark everywhere: the point and tariff no longer change during calculation. */
export function LockBadge() {
  return (
    <span className="lock-badge" title="Маршрут зафіксовано: пункт і тариф більше не змінюються під час розрахунку">
      <Icon name="lock" size={13} /> Маршрут зафіксовано
    </span>
  );
}
