import type { PanelId } from "./types";

/** ONE source for evidence tab names: used by the tabs AND the sign-off instructions. */
export const PANELS: { id: PanelId; label: string }[] = [
  { id: "anomaly", label: "Anomaly" },
  { id: "twin", label: "Digital twin" },
  { id: "citations", label: "Regulatory citations" },
  { id: "logistics", label: "Logistics" },
  { id: "reasoning", label: "Reasoning path" },
];

export const panelLabel = (id: PanelId): string => PANELS.find((p) => p.id === id)?.label ?? id;
