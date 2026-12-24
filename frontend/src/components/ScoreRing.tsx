interface ScoreRingProps {
  value: number;
  max?: number;
  label?: string;
}

const RADIUS = 44;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

export function ringTone(ratio: number): "high" | "mid" | "low" {
  if (ratio >= 0.7) return "high";
  if (ratio >= 0.5) return "mid";
  return "low";
}

export function ScoreRing({ value, max = 5, label = "out of 5" }: ScoreRingProps) {
  const ratio = Math.max(0, Math.min(1, value / max));
  return (
    <div
      className={`ring ${ringTone(ratio)}`}
      role="img"
      aria-label={`Overall score ${value.toFixed(1)} ${label}`}
    >
      <svg width="104" height="104" viewBox="0 0 104 104">
        <circle className="ring-track" cx="52" cy="52" r={RADIUS} fill="none" strokeWidth="8" />
        <circle
          className="ring-fill"
          cx="52"
          cy="52"
          r={RADIUS}
          fill="none"
          strokeWidth="8"
          strokeDasharray={CIRCUMFERENCE}
          strokeDashoffset={CIRCUMFERENCE * (1 - ratio)}
        />
      </svg>
      <div className="ring-label">
        <b>{value.toFixed(1)}</b>
        <small>{label}</small>
      </div>
    </div>
  );
}
