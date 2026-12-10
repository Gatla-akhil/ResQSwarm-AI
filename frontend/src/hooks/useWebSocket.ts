import { useEffect, useRef, useState } from "react";

export interface LiveEvent {
  event: string;
  timestamp: string;
  data: any;
}

export function useWebSocket(enabled: boolean, onEvent: (ev: LiveEvent) => void) {
  const [connected, setConnected] = useState(false);
  const [pollingMode, setPollingMode] = useState(false);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    if (!enabled) return;

    const isLocalHost =
      window.location.hostname === "localhost" ||
      window.location.hostname === "127.0.0.1";

    let ws: WebSocket | null = null;
    let reconnectTimer: number | undefined;
    let pingTimer: number | undefined;
    let pollTimer: number | undefined;
    let disposed = false;
    let retryAttempt = 0;

    const startPollingFallback = () => {
      if (pollTimer || disposed) return;
      setPollingMode(true);
      pollTimer = window.setInterval(() => {
        onEventRef.current({
          event: "http_sync",
          timestamp: new Date().toISOString(),
          data: {},
        });
      }, 15000);
    };

    if (!isLocalHost) {
      // On Vercel serverless deployments, persistent WebSockets are unavailable; use clean HTTP sync
      startPollingFallback();
      return () => {
        disposed = true;
        if (pollTimer) window.clearInterval(pollTimer);
      };
    }

    const connect = () => {
      if (disposed) return;
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const url = `${proto}//${window.location.host}/ws/live`;
      ws = new WebSocket(url);

      ws.onopen = () => {
        retryAttempt = 0;
        setConnected(true);
        setPollingMode(false);
        pingTimer = window.setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 25000);
      };

      ws.onmessage = (e) => {
        try {
          const msg = JSON.parse(e.data);
          if (msg?.event && msg.event !== "pong") {
            onEventRef.current(msg);
          }
        } catch {
          // ignore malformed messages
        }
      };

      ws.onclose = () => {
        setConnected(false);
        if (pingTimer) window.clearInterval(pingTimer);
        if (!disposed) {
          if (retryAttempt >= 2) {
            startPollingFallback();
          }
          const delayMs = Math.min(30000, 3000 * Math.pow(2, retryAttempt));
          retryAttempt += 1;
          reconnectTimer = window.setTimeout(connect, delayMs);
        }
      };
    };

    connect();

    return () => {
      disposed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (pingTimer) window.clearInterval(pingTimer);
      if (pollTimer) window.clearInterval(pollTimer);
      if (ws) ws.close();
    };
  }, [enabled]);

  return { connected, pollingMode };
}
