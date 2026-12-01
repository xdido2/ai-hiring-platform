/**
 * Wires one interview: socket, microphone, playback queue, avatar, state.
 *
 * Data path, voice mode:
 *   mic -> worklet (16 kHz PCM16, 20 ms) -> socket.sendAudio  (always, even in silence)
 *   socket audio_start + binary -> playback queue -> speakers
 *                                              \-> avatar.speechInput (lips)
 *   queue progress/done -> socket playback {progress|ended}
 *   playback_cancelled -> queue.cancel (sound stops this frame)
 *
 * Only this module talks to the socket; components read the store and call
 * the returned commands.
 */
import { createStore, type StoreApi } from "zustand/vanilla";
import type { InterviewMode } from "@/api/types";
import { startMic, type Mic } from "@/lib/audio/mic";
import { pcm16ToFloat, PlaybackQueue } from "@/lib/audio/playback-queue";
import { InterviewSocket, type Final } from "@/lib/ws/interview-socket";
import { ACK_UTTERANCE, SAMPLE_RATE, type ServerMessage } from "@/lib/ws/protocol";
import type { AvatarDriver } from "./avatar/types";
import { initialState, reduce, type RoomEvent, type RoomState } from "./state";

export interface ControllerOptions {
  audioContext: AudioContext;
  mode: InterviewMode;
  token: () => string | null;
  renewToken: () => Promise<string | null>;
}

export interface Controller {
  store: StoreApi<RoomState & { micLevel: number; muted: boolean }>;
  start(): void;
  dispose(): void;
  sendText(text: string): void;
  repeat(): void;
  stop(): void;
  switchToText(): void;
  setMuted(muted: boolean): void;
  attachAvatar(avatar: AvatarDriver | null): void;
}

const SLOW_BUFFER_BYTES = 192 * 1024; // ~6 s of 16 kHz PCM16 queued: the link can't keep up

export function createController(opts: ControllerOptions): Controller {
  const { audioContext: ctx } = opts;
  const store = createStore<RoomState & { micLevel: number; muted: boolean }>(() => ({
    ...initialState(opts.mode),
    micLevel: 0,
    muted: false,
  }));
  const dispatch = (event: RoomEvent) => store.setState((s) => ({ ...s, ...reduce(s, event) }));

  // Speech output: one gain feeding both the speakers and the avatar's lips.
  const speech = ctx.createGain();
  speech.connect(ctx.destination);
  let avatar: AvatarDriver | null = null;

  const queue = new PlaybackQueue(ctx, speech, {
    onSentence: (id, _index, text) => {
      if (id !== ACK_UTTERANCE && text) dispatch({ type: "local/caption", text });
      avatar?.sentenceStarted();
    },
    onStarted: (id) => socket.send({ type: "playback", utterance_id: id, event: "started", played_ms: 0 }),
    onProgress: (id, played) => socket.send({ type: "playback", utterance_id: id, event: "progress", played_ms: played }),
    onDone: (id, played) => {
      socket.send({ type: "playback", utterance_id: id, event: "ended", played_ms: played });
      dispatch({ type: "local/utterance-done", utteranceId: id });
    },
    onSpeaking: (speaking) => {
      dispatch({ type: "local/speaking", speaking });
      avatar?.setActivity(speaking ? "speaking" : store.getState().activity === "listening" ? "listening" : "idle");
    },
  });

  let mic: Mic | null = null;
  let disposed = false;
  let pendingAudio: { utteranceId: string; index: number; sampleRate: number; bytes: number; text: string } | null = null;
  let slowSince = 0;

  function onMessage(msg: ServerMessage) {
    switch (msg.type) {
      case "ready":
        dispatch(msg);
        socket.send({ type: "start", sample_rate: SAMPLE_RATE });
        if (msg.mode === "voice") void ensureMic();
        return;
      case "audio_start":
        pendingAudio = { utteranceId: msg.utterance_id, index: msg.sentence_index, sampleRate: msg.sample_rate, bytes: msg.bytes, text: msg.text };
        return;
      case "speech_end":
        if (queue.isCancelled(msg.utterance_id)) return;
        queue.speechEnd(msg.utterance_id);
        return;
      case "playback_cancelled": {
        const played = queue.cancel(msg.utterance_id);
        dispatch({ type: "local/cancelled", utteranceId: msg.utterance_id, playedMs: played });
        avatar?.setActivity("listening");
        return;
      }
      case "utterance_end":
        dispatch(msg);
        // Text mode: no audio follows, so the question is delivered now.
        if (store.getState().mode === "text") socket.send({ type: "playback", utterance_id: msg.utterance_id, event: "ended", played_ms: 0 });
        return;
      case "listening":
        dispatch(msg);
        avatar?.setActivity("listening");
        if (Math.random() < 0.5) avatar?.nod();
        return;
      case "turn_committed":
        dispatch(msg);
        avatar?.setActivity("thinking");
        return;
      case "notice":
        dispatch(msg);
        if (msg.code === "mode_switched") stopMic();
        return;
      case "ended":
        dispatch(msg);
        stopMic();
        // The closing words are already queued: let them finish before the end screen.
        void queue.drain(9000).then(() => dispatch({ type: "local/drained" }));
        return;
      default:
        dispatch(msg);
    }
  }

  function onAudio(data: ArrayBuffer) {
    const meta = pendingAudio;
    pendingAudio = null;
    // A cancelled TTS task can leave an audio_start without its frame: check the length.
    if (!meta || data.byteLength !== meta.bytes) return;
    if (queue.isCancelled(meta.utteranceId)) return;
    queue.enqueue(meta.utteranceId, meta.index, pcm16ToFloat(data), meta.sampleRate || SAMPLE_RATE, meta.text);
  }

  function onFinal(final: Final) {
    stopMic();
    switch (final.kind) {
      case "ended":
        if (store.getState().phase !== "ending") dispatch({ type: "local/final", phase: "ended", end: store.getState().end ?? { reason: "completed" } });
        return;
      case "elsewhere":
        queue.clear();
        dispatch({ type: "local/final", phase: "elsewhere" });
        return;
      case "closed":
        queue.clear();
        dispatch({ type: "local/final", phase: "ended", end: { reason: /rejoin|passed/i.test(final.reason) ? "timeout" : "closed" } });
        return;
      case "timeout":
        queue.clear();
        dispatch({ type: "local/final", phase: "ended", end: { reason: "timeout" } });
        return;
      default:
        queue.clear();
        dispatch({ type: "local/final", phase: "failed", end: { reason: "technical" } });
    }
  }

  const socket = new InterviewSocket({
    url: `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/interview`,
    token: opts.token,
    renewToken: opts.renewToken,
    handlers: {
      onMessage,
      onAudio,
      onState: (state) => {
        dispatch({ type: "local/socket", state });
        if (state === "reconnecting") queue.clear();
      },
      onFinal,
    },
  });

  async function ensureMic() {
    if (mic) return;
    try {
      mic = await startMic({
        audioContext: ctx,
        onFrame: (frame) => {
          socket.sendAudio(frame);
          // EC-N-07: a link that can't drain 20 ms frames in real time.
          if (socket.bufferedAmount > SLOW_BUFFER_BYTES) {
            slowSince ||= Date.now();
            if (Date.now() - slowSince > 3000 && store.getState().notice !== "slow") dispatch({ type: "local/notice", code: "slow" });
          } else slowSince = 0;
        },
        onLevel: (level) => {
          const prev = store.getState().micLevel;
          if (Math.abs(prev - level) > 0.004) store.setState({ micLevel: level });
        },
        onLost: () => dispatch({ type: "local/notice", code: "micLost" }),
      });
      mic.setMuted(store.getState().muted);
    } catch {
      dispatch({ type: "local/notice", code: "micLost" });
    }
  }

  function stopMic() {
    mic?.stop();
    mic = null;
    store.setState({ micLevel: 0 });
  }

  return {
    store,
    start() {
      void ctx.resume();
      socket.connect();
    },
    dispose() {
      disposed = true;
      avatar = null;
      stopMic();
      queue.dispose();
      socket.dispose();
      speech.disconnect();
    },
    sendText(text) {
      const clean = text.trim().slice(0, 4000);
      if (!clean) return;
      socket.send({ type: "text_answer", text: clean });
      dispatch({ type: "local/answer-sent", text: clean });
    },
    repeat() {
      socket.send({ type: "control", action: "repeat" });
    },
    stop() {
      socket.send({ type: "control", action: "stop" });
    },
    switchToText() {
      socket.send({ type: "control", action: "switch_to_text" });
    },
    setMuted(muted) {
      store.setState({ muted });
      mic?.setMuted(muted);
    },
    attachAvatar(next) {
      if (avatar) {
        try {
          speech.disconnect(avatar.speechInput);
        } catch {
          /* already disconnected by dispose() */
        }
      }
      avatar = next;
      if (avatar && !disposed) speech.connect(avatar.speechInput);
    },
  };
}
