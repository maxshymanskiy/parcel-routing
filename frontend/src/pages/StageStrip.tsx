import { Link } from "react-router";
import type { Stage } from "../api/types";
import { CountUp } from "../ui/CountUp";
import { Icon } from "../ui/Icon";

export interface StageStep {
  stage: Stage;
  title: string;
  count: number;
  more?: boolean;
  note: string;
  /** Part of the step that is already done, drawn as a thin bar under the note. */
  share?: number;
}

interface Props {
  steps: StageStep[];
  /** Column shown on a phone, where the strip doubles as the column switcher. */
  selected: Stage;
  onSelect: (stage: Stage) => void;
  onHover: (stage: Stage | null) => void;
}

/** The order route through the cabinet: each step points at its board column, the last one opens «Відправлені». */
export function StageStrip({ steps, selected, onSelect, onHover }: Props) {
  return (
    <nav className="card pipeline" aria-label="Етапи замовлень" onPointerLeave={() => onHover(null)}>
      <ol>
        {steps.map((step) => {
          const body = (
            <>
              <span className="pipeline-title">
                <span className={`dot dot-${step.stage}`} />
                {step.title}
              </span>
              <span className="pipeline-count">
                <CountUp value={step.count} suffix={step.more ? "+" : ""} />
              </span>
              <span className="pipeline-note">{step.note}</span>
              {step.share !== undefined && (
                <span className="pipeline-bar" aria-hidden="true">
                  <span style={{ width: `${Math.round(step.share * 100)}%` }} />
                </span>
              )}
            </>
          );
          return (
            <li key={step.stage} className="pipeline-step">
              {step.stage === "sent" ? (
                <Link className="pipeline-target" to="/sent">
                  {body}
                  <Icon name="arrow" size={16} />
                </Link>
              ) : (
                <button
                  type="button"
                  className="pipeline-target"
                  aria-controls={`column-${step.stage}`}
                  data-selected={selected === step.stage || undefined}
                  onClick={() => onSelect(step.stage)}
                  onPointerEnter={() => onHover(step.stage)}
                  onFocus={() => onHover(step.stage)}
                  onBlur={() => onHover(null)}
                >
                  {body}
                </button>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
