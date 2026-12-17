import { useEffect, useRef, useState } from "react";

/** Number that rolls from its previous value to the new one; still when the user prefers less motion. */
export function useCountUp(target: number, duration = 650) {
  const [value, setValue] = useState(0);
  const shown = useRef(0);

  useEffect(() => {
    const start = shown.current;
    if (start === target || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      shown.current = target;
      setValue(target);
      return;
    }
    const began = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      const progress = Math.min(1, (now - began) / duration);
      const next = Math.round(start + (target - start) * (1 - (1 - progress) ** 3));
      shown.current = next;
      setValue(next);
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration]);

  return value;
}

export function CountUp({ value, suffix = "" }: { value: number; suffix?: string }) {
  const shown = useCountUp(value);
  return (
    <span className="num" aria-label={`${value}${suffix}`}>
      {shown}
      {suffix}
    </span>
  );
}