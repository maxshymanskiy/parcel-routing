import { Icon } from "./Icon";

/** Marks an order whose pickup point or delivery differs from what the buyer chose at checkout. */
export function RouteChanged({ initial }: { initial: string | null }) {
  return (
    <span className="changed-badge" title={`Покупець обирав: ${initial ?? "адресу не вказано"}`}>
      <Icon name="route" size={13} /> Пункт змінено
    </span>
  );
}
