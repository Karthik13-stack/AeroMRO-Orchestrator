import { useEffect, useRef } from "react";

export interface PlotProps {
  data: unknown[];
  layout: Record<string, unknown>;
  height?: number;
  label: string;
}

const AXIS = { gridcolor: "rgba(237,237,237,0.084)", zerolinecolor: "rgba(237,237,237,0.14)", linecolor: "rgba(237,237,237,0.245)", tickfont: { color: "#a1a1a6", family: "JetBrains Mono, monospace", size: 11 } };

/** Plotly (lazy-loaded chunk) with the HUD theme applied. */
export default function Plot({ data, layout, height = 280, label }: PlotProps) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let cancelled = false;
    const el = ref.current;
    if (!el) return;
    import("plotly.js-basic-dist-min").then((mod) => {
      if (cancelled || !ref.current) return;
      const Plotly = (mod as unknown as { default: typeof mod.default }).default ?? mod;
      const l = {
        paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", height, margin: { l: 56, r: 16, t: 12, b: 40 },
        font: { color: "#ededed", family: "Instrument Sans, sans-serif" }, showlegend: false, autosize: true,
        ...layout,
        xaxis: { ...AXIS, ...((layout.xaxis as object) ?? {}) }, yaxis: { ...AXIS, ...((layout.yaxis as object) ?? {}) },
      };
      void Plotly.react(ref.current, data, l, { displayModeBar: false, responsive: true, staticPlot: false });
    });
    return () => {
      cancelled = true;
    };
  }, [data, layout, height]);
  useEffect(() => {
    const el = ref.current;
    return () => {
      if (el) import("plotly.js-basic-dist-min").then((m) => (m as unknown as { default: { purge: (e: HTMLElement) => void } }).default.purge(el)).catch(() => undefined);
    };
  }, []);
  return <div ref={ref} className="plot" role="img" aria-label={label} style={{ minHeight: height }} />;
}
