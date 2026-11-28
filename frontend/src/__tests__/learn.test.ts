import { describe, expect, it } from "vitest";
import { runDetector, severityFor, ticketValue } from "../lib/learn";

describe("guide teaching models", () => {
  it("uses the detector's severity limits", () => {
    expect(severityFor(11.9, 0, 0)).toBeNull();
    expect(severityFor(12, 0, 0)).toBe("ADVISORY");
    expect(severityFor(24, 0, 0)).toBe("CAUTION");
    expect(severityFor(48, 0, 0)).toBe("WARNING");
    expect(severityFor(0, 0, 12)).toBe("WARNING");
  });
  it("stays quiet on steady data and escalates after a drift starts", () => {
    expect(runDetector(160, null, 0, 1).every((p) => p.severity === null)).toBe(true);
    const faulty = runDetector(160, 80, 0.8, 1);
    expect(faulty.slice(0, 80).every((p) => p.severity === null)).toBe(true);
    expect(faulty.at(-1)!.severity).toBe("WARNING");
  });
  it("reproduces the documented WARNING ticket example", () => {
    const v = ticketValue({ probability: 0.75, unplannedHours: 96, plannedHours: 16, technicians: 1, aogCostPerHour: 15000, labourRate: 95, partsCost: 4200, flightHoursPerDay: 8 });
    expect(v.aogHoursAvoided).toBe(60);
    expect(v.saved).toBe(894280);
    expect(v.flightHoursSaved).toBe(20);
  });
});
