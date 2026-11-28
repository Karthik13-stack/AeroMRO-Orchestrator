import { describe, expect, it } from "vitest";
import { channelSeverity, deviation, fmtDeviation, mergeSeries } from "../lib/fleet";
import type { AnomalyEvent, ProposalSummary } from "../lib/types";

const event = (over: Partial<AnomalyEvent>) => ({ aircraft_id: "AC-002", channel: "strain_amp", severity: "CAUTION", flight_index: 100, ...over }) as AnomalyEvent;

describe("fleet readings", () => {
  it("appends only newer live points to the fetched history", () => {
    expect(mergeSeries([[1, 1], [2, 1]], [[2, 9], [3, 1.1]])).toEqual([[1, 1], [2, 1], [3, 1.1]]);
  });
  it("shows deviation from baseline, or a dash when there is no reading", () => {
    expect(fmtDeviation(deviation([5, 1.032]))).toBe("+3.2 %");
    expect(fmtDeviation(deviation([5, 0.99]))).toBe("−1.0 %");
    expect(fmtDeviation(deviation(undefined))).toBe("–");
  });
  it("takes the worst recent severity, ignoring stale events and events from an earlier run", () => {
    const events = [event({}), event({ severity: "WARNING", flight_index: 5 }), event({ severity: "WARNING", flight_index: 900 })];
    expect(channelSeverity("AC-002", "strain_amp", events, [], 150)).toBe("CAUTION");
    expect(channelSeverity("AC-001", "strain_amp", events, [], 150)).toBeNull();
  });
  it("keeps an open draft's severity however old the event is", () => {
    const open = [{ component_id: "AC-002-WING-SPAR-FIT-L", severity: "WARNING" } as ProposalSummary];
    expect(channelSeverity("AC-002", "strain_amp", [], open, 9999)).toBe("WARNING");
  });
});
