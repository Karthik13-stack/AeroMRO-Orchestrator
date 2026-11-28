export type Topic = "telemetry.windowed" | "anomaly.events" | "proposal.updates";
export interface LiveMessage {
  topic: string;
  data: any; // eslint-disable-line @typescript-eslint/no-explicit-any
}

export function wsUrl(topics: Topic[], loc: Pick<Location, "protocol" | "host"> = window.location): string {
  const proto = loc.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${loc.host}/ws?topics=${topics.join(",")}`;
}

/** Connects with automatic reconnect (capped exponential backoff). Returns a close function. */
export function connectLive(
  topics: Topic[],
  onMessage: (m: LiveMessage) => void,
  onStatus?: (connected: boolean) => void,
  Socket: typeof WebSocket = WebSocket,
): () => void {
  let ws: WebSocket | null = null;
  let closed = false;
  let attempt = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const open = () => {
    if (closed) return;
    ws = new Socket(wsUrl(topics));
    ws.onopen = () => {
      attempt = 0;
      onStatus?.(true);
    };
    ws.onmessage = (ev: MessageEvent) => {
      try {
        const m = JSON.parse(String(ev.data)) as LiveMessage;
        if (m.topic !== "hello") onMessage(m);
      } catch {
        /* ignore malformed frames */
      }
    };
    ws.onclose = () => {
      onStatus?.(false);
      if (closed) return;
      attempt += 1;
      timer = setTimeout(open, Math.min(8000, 400 * 2 ** attempt));
    };
    ws.onerror = () => ws?.close();
  };
  open();
  return () => {
    closed = true;
    if (timer) clearTimeout(timer);
    ws?.close();
  };
}
