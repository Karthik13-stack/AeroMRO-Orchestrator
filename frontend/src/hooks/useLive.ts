import { useEffect, useRef, useState } from "react";
import { connectLive, type LiveMessage, type Topic } from "../lib/ws";
import type { SeriesPoint } from "../lib/types";

export interface LiveState {
  connected: boolean;
  flight: number | null;
  points: Record<string, SeriesPoint[]>; // key "AC-001|strain_amp"
  anomalyTick: number;
  proposalTick: number;
}

const MAX = 400;

/** Subscribes to the WebSocket topics and merges downsampled telemetry points into ring buffers. */
export function useLive(topics: Topic[] = ["telemetry.windowed", "anomaly.events", "proposal.updates"]): LiveState {
  const [state, setState] = useState<LiveState>({ connected: false, flight: null, points: {}, anomalyTick: 0, proposalTick: 0 });
  const buf = useRef<Record<string, SeriesPoint[]>>({});
  useEffect(() => {
    const close = connectLive(
      topics,
      (m: LiveMessage) => {
        if (m.topic === "telemetry.windowed") {
          const d = m.data as { flight: number; points: { aircraft_id: string; channel: string; value: number }[] };
          for (const p of d.points) {
            const k = `${p.aircraft_id}|${p.channel}`;
            const arr = (buf.current[k] ??= []);
            if (!arr.length || arr[arr.length - 1][0] < d.flight) arr.push([d.flight, p.value]);
            if (arr.length > MAX) arr.shift();
          }
          setState((s) => ({ ...s, flight: d.flight, points: { ...buf.current } }));
        } else if (m.topic === "anomaly.events") setState((s) => ({ ...s, anomalyTick: s.anomalyTick + 1 }));
        else if (m.topic === "proposal.updates") setState((s) => ({ ...s, proposalTick: s.proposalTick + 1 }));
      },
      (connected) => setState((s) => ({ ...s, connected })),
    );
    return close;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return state;
}
