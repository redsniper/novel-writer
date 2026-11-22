import { useEffect, useRef } from "react";
import { API_BASE, TOKEN } from "./api";

export interface StreamEvent {
  type: string;
  data: Record<string, unknown>;
}

/**
 * One authenticated SSE connection per open project. The backend's first
 * event is a full snapshot, so reconnect does not need Last-Event-ID.
 */
export function useSessionStream(
  sessionId: string | null,
  onEvent: (event: StreamEvent) => void,
  enabled = true,
): void {
  const handler = useRef(onEvent);
  handler.current = onEvent;

  useEffect(() => {
    if (!sessionId || !enabled) return;
    let stopped = false;
    let controller: AbortController | null = null;

    const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

    async function connect() {
      while (!stopped) {
        controller = new AbortController();
        try {
          const response = await fetch(
            `${API_BASE}/sessions/${sessionId}/events`,
            {
              headers: {
                Authorization: `Bearer ${TOKEN}`,
                Accept: "text/event-stream",
              },
              signal: controller.signal,
            },
          );
          if (!response.ok || !response.body) {
            throw new Error(`SSE ${response.status}`);
          }
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          while (!stopped) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            let boundary = buffer.indexOf("\n\n");
            while (boundary >= 0) {
              const frame = buffer.slice(0, boundary);
              buffer = buffer.slice(boundary + 2);
              parseFrame(frame);
              boundary = buffer.indexOf("\n\n");
            }
          }
        } catch (error) {
          if (stopped || (error instanceof DOMException && error.name === "AbortError")) {
            return;
          }
        }
        if (!stopped) await sleep(1800);
      }
    }

    function parseFrame(frame: string) {
      let eventType = "message";
      const dataLines: string[] = [];
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) eventType = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
      }
      if (!dataLines.length) return;
      try {
        const data = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
        handler.current({ type: eventType, data });
      } catch {
        // Ignore malformed frames; the snapshot on reconnect is authoritative.
      }
    }

    void connect();
    return () => {
      stopped = true;
      controller?.abort();
    };
  }, [sessionId, enabled]);
}
