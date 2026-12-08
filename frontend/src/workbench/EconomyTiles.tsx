import type { Calculation } from "../api/types";
import { amount } from "../format";
import { Icon } from "../ui/Icon";
import { economy } from "./economy";

interface Props {
  calculation?: Calculation;
  loading: boolean;
  onSuggest?: () => void;
}

/** Two tiles shared by the board and the batch page: what delivery costs now and what the plan saved. */
export function EconomyTiles({ calculation, loading, onSuggest }: Props) {
  const data = economy(calculation);
  const state = data?.saving == null ? "" : data.saving > 0 ? "good" : "warn";
  return (
    <>
      <article className="kpi">
        <p className="kpi-label">Доставка партії</p>
        <p className="kpi-value">{data ? amount(data.total) : "—"}</p>
        <p className="kpi-note">
          {data ? `магазин ${amount(data.store)} · покупці ${amount(data.customer)}${data.complete ? "" : " · частково"}` : loading ? "розраховуємо…" : "з’явиться після розрахунку"}
        </p>
      </article>
      <article className={`kpi saving-tile ${state}`}>
        <p className="kpi-label">Економія</p>
        <p className="kpi-value">
          {data?.saving == null ? "—" : data.saving > 0 ? amount(data.saving) : data.saving === 0 ? "Поки 0 ₴" : `+${amount(-data.saving)}`}
        </p>
        <p className="kpi-note">
          {data?.saving == null
            ? data
              ? data.missingSizes
                ? "додайте габарити коробок, щоб порівняти з пунктами покупців"
                : "для пунктів покупців бракує цін"
              : "до пунктів, які вибрали покупці"
            : data.saving > 0
              ? `було б ${amount(data.before)} у пунктах покупців`
              : data.saving === 0
                ? "план збігається з пунктами покупців"
                : "дорожче за пункти покупців — швидша доставка"}
        </p>
        {onSuggest && (
          <button type="button" className="button small" disabled={!calculation} onClick={onSuggest}>
            <Icon name="search" size={16} /> Найкращий варіант
          </button>
        )}
      </article>
    </>
  );
}
