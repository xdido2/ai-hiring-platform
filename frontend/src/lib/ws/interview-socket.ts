/**
 * The single owner of the interview WebSocket (code-layout.md: two sockets
 * for one session is the bug that produces duplicate sessions).
 *
 * - Auth is the first text frame; the token never goes in the URL.
 * - 4409 while connecting usually means our own previous socket has not let
 *   go of the lock yet (a reload): retry for ~6 s before giving up.
 * - An abnormal drop reconnects with backoff while the 120 s rejoin window
 *   is open; the server resumes at the same question.
 * - 4403 means the session credential expired: ask for a fresh one (the
 *   caller re-exchanges the invite) and reconnect once.
 * Receiving never waits on sending: onmessage only dispatches.
 */
import { CLOSE, type ClientMessage, type ServerMessage } from "./protocol";

export type SocketState = "connecting" | "open" | "reconnecting" | "closed";

export type Final =
  | { kind: "ended" } // normal close after `ended`
  | { kind: "elsewhere" } // another tab took over
  | { kind: "closed"; reason: string } // 4410
  | { kind: "timeout" } // could not rejoin in the window
  | { kind: "refused" } // credential could not be renewed
  | { kind: "error"; reason: string };

export interface SocketHandlers {
  onMessage(msg: ServerMessage): void;
  onAudio(data: ArrayBuffer): void;
  onState(state: SocketState): void;
  onFinal(final: Final): void;
}

interface Options {
  url: string;
  token: () => string | null;
  renewToken: () => Promise<string | null>;
  handlers: SocketHandlers;
  rejoinWindowMs?: number;
}

export class InterviewSocket {
  private ws: WebSocket | null = null;
  private state: SocketState = "connecting";
  private disposed = false;
  private readied = false;
  private endedSeen = false;
  private lockRetries = 0;
  private renewed = false;
  private droppedAt: number | null = null;
  private attempt = 0;
  private timer = 0;
  private readonly opts: Options;

  constructor(opts: Options) {
    this.opts = { rejoinWindowMs: 120_000, ...opts };
  }

  get bufferedAmount() {
    return this.ws?.bufferedAmount ?? 0;
  }

  get isOpen() {
    return this.state === "open" && this.ws?.readyState === WebSocket.OPEN;
  }

  connect() {
    if (this.disposed) return;
    const token = this.opts.token();
    if (!token) {
      void this.renew();
      return;
    }
    this.readied = false;
    const ws = new WebSocket(this.opts.url);
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token } satisfies ClientMessage));
    ws.onmessage = (ev) => {
      if (ws !== this.ws) return;
      if (typeof ev.data !== "string") {
        this.opts.handlers.onAudio(ev.data as ArrayBuffer);
        return;
      }
      let msg: ServerMessage;
      try {
        msg = JSON.parse(ev.data) as ServerMessage;
      } catch {
        return;
      }
      if (msg.type === "ready") {
        this.readied = true;
        this.lockRetries = 0;
        this.attempt = 0;
        this.droppedAt = null;
        this.renewed = false;
        this.setState("open");
      }
      if (msg.type === "ended") this.endedSeen = true;
      this.opts.handlers.onMessage(msg);
    };
    ws.onclose = (ev) => {
      if (ws !== this.ws) return;
      this.ws = null;
      this.handleClose(ev.code, ev.reason);
    };
  }

  send(msg: ClientMessage) {
    if (this.ws?.readyState === WebSocket.OPEN && this.readied) this.ws.send(JSON.stringify(msg));
  }

  sendAudio(frame: ArrayBuffer) {
    if (this.ws?.readyState === WebSocket.OPEN && this.readied) this.ws.send(frame);
  }

  dispose() {
    this.disposed = true;
    window.clearTimeout(this.timer);
    const ws = this.ws;
    this.ws = null;
    if (ws && ws.readyState <= WebSocket.OPEN) ws.close(1000, "bye");
  }

  private setState(next: SocketState) {
    if (this.state === next) return;
    this.state = next;
    this.opts.handlers.onState(next);
  }

  private finish(final: Final) {
    this.setState("closed");
    this.disposed = true;
    this.opts.handlers.onFinal(final);
  }

  private handleClose(code: number, reason: string) {
    if (this.disposed) return;
    if (this.endedSeen || code === CLOSE.normal) return this.finish({ kind: "ended" });
    if (code === CLOSE.closed) return this.finish({ kind: "closed", reason });
    if (code === CLOSE.unauthenticated) return this.finish({ kind: "error", reason });
    if (code === CLOSE.elsewhere) {
      // Before `ready`: probably our own previous socket (reload); after: someone else took over.
      if (!this.readied && this.lockRetries < 40) {
        this.lockRetries += 1;
        this.timer = window.setTimeout(() => this.connect(), 150);
        return;
      }
      return this.finish({ kind: "elsewhere" });
    }
    if (code === CLOSE.refused) {
      void this.renew();
      return;
    }
    // Abnormal drop (1001/1006/1011/1012, 4400): reconnect inside the rejoin window.
    this.droppedAt ??= Date.now();
    if (Date.now() - this.droppedAt > (this.opts.rejoinWindowMs ?? 120_000)) return this.finish({ kind: "timeout" });
    this.setState("reconnecting");
    const delay = Math.min(5000, 400 * 2 ** this.attempt);
    this.attempt += 1;
    this.timer = window.setTimeout(() => this.connect(), delay);
  }

  private async renew() {
    if (this.renewed) return this.finish({ kind: "refused" });
    this.renewed = true;
    this.setState("reconnecting");
    const fresh = await this.opts.renewToken().catch(() => null);
    if (!fresh || this.disposed) return this.finish({ kind: "refused" });
    this.connect();
  }
}
