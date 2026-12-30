import { getAccessToken, refreshSession } from "./api";

export interface RealtimeEvent<T = unknown> {
  topic: string;
  event: string;
  data: T;
}

type Handler = (e: RealtimeEvent) => void;

/**
 * One WebSocket per tab, multiplexing many topic subscriptions.
 * Reconnects with backoff and re-subscribes; `onReconnect` lets views refetch
 * whatever they may have missed while offline.
 */
class Realtime {
  private ws: WebSocket | null = null;
  private handlers = new Map<string, Set<Handler>>();
  private direct = new Map<string, Set<Handler>>();
  private reconnectListeners = new Set<() => void>();
  private attempts = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private heartbeat: ReturnType<typeof setInterval> | null = null;
  private stopped = true;
  private everConnected = false;

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    this.everConnected = false;
    if (this.timer) clearTimeout(this.timer);
    if (this.heartbeat) clearInterval(this.heartbeat);
    this.ws?.close();
    this.ws = null;
  }

  subscribe(topic: string, handler: Handler): () => void {
    let set = this.handlers.get(topic);
    if (!set) {
      set = new Set();
      this.handlers.set(topic, set);
      this.send({ op: "subscribe", topic });
    }
    set.add(handler);
    return () => {
      set.delete(handler);
      if (set.size === 0) {
        this.handlers.delete(topic);
        this.send({ op: "unsubscribe", topic });
      }
    };
  }

  /** For topics the server delivers without being asked, like your own user topic. */
  on(topic: string, handler: Handler): () => void {
    const set = this.direct.get(topic) ?? new Set();
    this.direct.set(topic, set.add(handler));
    return () => {
      set.delete(handler);
      if (set.size === 0 && this.direct.get(topic) === set) this.direct.delete(topic);
    };
  }

  onReconnect(fn: () => void): () => void {
    this.reconnectListeners.add(fn);
    return () => this.reconnectListeners.delete(fn);
  }

  typing(channelId: string): void {
    this.send({ op: "typing", channel_id: channelId });
  }

  send(msg: object): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(msg));
  }

  private connect(): void {
    const token = getAccessToken();
    if (!token || this.stopped) return;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws?token=${encodeURIComponent(token)}`);
    this.ws = ws;

    ws.onopen = () => {
      this.attempts = 0;
      for (const topic of this.handlers.keys()) this.send({ op: "subscribe", topic });
      if (this.everConnected) this.reconnectListeners.forEach((fn) => fn());
      this.everConnected = true;
      this.heartbeat = setInterval(() => this.send({ op: "ping" }), 25_000);
    };

    ws.onmessage = (msg) => {
      const data = JSON.parse(msg.data);
      if (!data.topic || !data.event) return; // control frame (ready/subscribed/pong/error)
      this.handlers.get(data.topic)?.forEach((fn) => fn(data as RealtimeEvent));
      this.direct.get(data.topic)?.forEach((fn) => fn(data as RealtimeEvent));
    };

    ws.onclose = async (e) => {
      if (this.heartbeat) clearInterval(this.heartbeat);
      if (this.stopped || this.ws !== ws) return;
      if (e.code === 4401 && !(await refreshSession())) return; // logged out
      const delay = Math.min(30_000, 500 * 2 ** this.attempts++) + Math.random() * 500;
      this.timer = setTimeout(() => this.connect(), delay);
    };
  }
}

export const realtime = new Realtime();
