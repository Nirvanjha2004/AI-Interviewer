import { useId } from "react";

interface CallbackMarkProps {
  size?: number;
  /** "talking" moves the mouth and sends out sound waves continuously. */
  mood?: "idle" | "talking";
  title?: string;
}

/**
 * Callback's mascot: a round golden buddy wearing a headset.
 * Original artwork; animated with CSS (see .cb-* rules in index.css).
 */
export function CallbackMark({ size = 32, mood = "idle", title }: CallbackMarkProps) {
  const gid = useId().replace(/:/g, "");
  return (
    <svg
      className={`cb-mark ${mood}`}
      width={size}
      height={size}
      viewBox="0 0 64 64"
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
    >
      <defs>
        <radialGradient id={`cb-g-${gid}`} cx="38%" cy="30%" r="75%">
          <stop offset="0%" stopColor="#fff4dc" />
          <stop offset="35%" stopColor="#efd09a" />
          <stop offset="75%" stopColor="#c48d4b" />
          <stop offset="100%" stopColor="#8a5a26" />
        </radialGradient>
      </defs>

      <g className="cb-waves" fill="none" stroke="#d9b06b" strokeWidth="3" strokeLinecap="round">
        <path className="w1" d="M55 27 Q59 34 55 41" />
        <path className="w2" d="M59.5 22.5 Q66 34 59.5 45.5" />
      </g>

      <g className="cb-body">
        <circle cx="31" cy="35" r="20" fill={`url(#cb-g-${gid})`} />
        {/* headset */}
        <path d="M10 34 A21 21 0 0 1 52 34" fill="none" stroke="#15131a" strokeWidth="3.6" strokeLinecap="round" />
        <rect x="6.5" y="29" width="7.5" height="13" rx="3.75" fill="#15131a" />
        <rect x="48" y="29" width="7.5" height="13" rx="3.75" fill="#15131a" />
        <path d="M10 41.5 Q11.5 51 22 48.5" fill="none" stroke="#15131a" strokeWidth="2.6" strokeLinecap="round" />
        <circle className="cb-mic" cx="23.2" cy="48.2" r="2.7" fill="#94622a" stroke="#15131a" strokeWidth="1.2" />
        {/* face */}
        <g className="cb-eyes">
          <ellipse cx="25" cy="32" rx="2.7" ry="3.5" fill="#15131a" />
          <ellipse cx="37" cy="32" rx="2.7" ry="3.5" fill="#15131a" />
          <circle cx="25.9" cy="30.8" r="0.9" fill="#fff" />
          <circle cx="37.9" cy="30.8" r="0.9" fill="#fff" />
        </g>
        <ellipse cx="19.5" cy="39" rx="3" ry="1.8" fill="#e5826b" opacity=".45" />
        <ellipse cx="42.5" cy="39" rx="3" ry="1.8" fill="#e5826b" opacity=".45" />
        <path className="cb-smile" d="M27 40.5 Q31 44 35 40.5" fill="none" stroke="#15131a" strokeWidth="2" strokeLinecap="round" />
        <ellipse className="cb-mouth" cx="31" cy="41.8" rx="3" ry="2.2" fill="#5a2418" />
      </g>
    </svg>
  );
}
