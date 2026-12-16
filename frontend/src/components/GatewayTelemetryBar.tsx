import { useState } from "react";
import {
  formatUsdCost,
  LLMCallTelemetry,
  summarizeGatewayCalls,
  toggleGatewayChaos,
} from "../lib/interviewApi";

interface GatewayTelemetryBarProps {
  apiBaseUrl: string;
  calls: LLMCallTelemetry[];
}

export function GatewayTelemetryBar({
  apiBaseUrl,
  calls,
}: GatewayTelemetryBarProps) {
  const [outageOn, setOutageOn] = useState(false);
  const [busy, setBusy] = useState(false);

  const summary = summarizeGatewayCalls(calls);

  const handleToggleChaos = async () => {
    setBusy(true);
    try {
      const next = await toggleGatewayChaos(apiBaseUrl, !outageOn);
      setOutageOn(next);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="gateway-bar" aria-label="LLM Gateway telemetry and chaos controls">
      <div className="gateway-stats">
        <span className={`badge ${summary.lastProvider === "fallback" ? "barge" : "live"}`}>
          Provider: {summary.lastProvider.toUpperCase()}
        </span>
        <span className="badge">
          Cost: {formatUsdCost(summary.totalCostUsd)}
        </span>
        <span className="badge">Tokens: {summary.totalTokens}</span>
        {summary.fallbackCount > 0 && (
          <span className="badge barge">
            Failovers: {summary.fallbackCount}
          </span>
        )}
      </div>

      <button
        type="button"
        className={outageOn ? "btn-danger" : "btn-secondary"}
        onClick={handleToggleChaos}
        disabled={busy}
      >
        {outageOn
          ? "Primary Outage ACTIVE (Click to Restore)"
          : "Simulate Primary Outage (Chaos Test)"}
      </button>
    </section>
  );
}
