import { Link } from "react-router";

interface MarkProps {
  size?: number;
  /** "light" draws a paper tile for dark backgrounds. */
  tone?: "ink" | "light" | "bare";
}

/** The Callback mark: a "C" that curls back to a signal dot. */
export function LogoMark({ size = 26, tone = "ink" }: MarkProps) {
  const tile = tone === "light" ? "#EDEBE6" : "#17171B";
  const stroke = tone === "light" ? "#121215" : tone === "bare" ? "#EDEBE6" : "#F4F2ED";
  const dot = tone === "light" ? "#C43E1A" : "#F06A3F";
  return (
    <svg width={size} height={size} viewBox="0 0 26 26" aria-hidden="true">
      {tone !== "bare" && <rect width="26" height="26" rx="7" fill={tile} />}
      <path d="M17.5 9.2A5.6 5.6 0 1 0 18 16" fill="none" stroke={stroke} strokeWidth="2.2" strokeLinecap="round" />
      <circle cx="18.6" cy="16.6" r="2" fill={dot} />
    </svg>
  );
}

export function Logo({ size = 26, tone = "ink", to = "/" }: MarkProps & { to?: string }) {
  return (
    <Link to={to} className={`logo ${tone === "light" ? "on-dark" : ""}`} aria-label="Callback home">
      <LogoMark size={size} tone={tone} />
      <span>Callback</span>
    </Link>
  );
}
