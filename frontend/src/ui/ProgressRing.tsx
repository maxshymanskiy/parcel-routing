import type { CSSProperties } from "react";

interface Props {
  value: number;
  total: number;
  label: string;
  size?: number;
}

/** Share of handed-over boxes as a ring with the percentage inside. */
export function ProgressRing({ value, total, label, size = 44 }: Props) {
  const share = total ? Math.min(1, value / total) : 0;
  const radius = (size - 6) / 2;
  const length = 2 * Math.PI * radius;
  return (
    <span className="ring" role="img" aria-label={label} data-done={(total > 0 && share === 1) || undefined} style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle className="ring-track" cx={size / 2} cy={size / 2} r={radius} />
        <circle
          className="ring-fill"
          cx={size / 2}
          cy={size / 2}
          r={radius}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
          strokeDasharray={length}
          strokeDashoffset={length * (1 - share)}
          style={{ "--ring-length": length } as CSSProperties}
        />
      </svg>
      <span className="ring-label" aria-hidden="true">
        {Math.round(share * 100)}%
      </span>
    </span>
  );
}
