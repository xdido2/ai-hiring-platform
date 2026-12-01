/**
 * Microphone capture worklet: native rate (usually 48 kHz) -> 16 kHz mono
 * PCM16, posted as 20 ms frames (320 samples, 640 bytes).
 *
 * Resampling happens here, on the audio thread, because the server
 * resamples each frame on its own (domain/audio.py) and per-frame
 * resampling leaves edge artefacts that hurt VAD and STT.
 *
 * Muted frames are zeros, not silence-by-absence: the server's VAD ends a
 * turn only on received silence, so the stream must never stop.
 */
import { Downsampler } from "./downsampler";

declare const sampleRate: number;
declare function registerProcessor(name: string, ctor: unknown): void;
declare class AudioWorkletProcessor {
  readonly port: MessagePort;
}

const FRAME = 320;

class CaptureProcessor extends AudioWorkletProcessor {
  private readonly down = new Downsampler(sampleRate, 16_000);
  private readonly frame = new Int16Array(FRAME);
  private fill = 0;
  private muted = false;
  private sumSq = 0;
  private readonly emit = (sample: number) => {
    const v = this.muted ? 0 : Math.max(-1, Math.min(1, sample));
    this.frame[this.fill++] = v < 0 ? v * 0x8000 : v * 0x7fff;
    this.sumSq += v * v;
    if (this.fill === FRAME) {
      const out = this.frame.slice(0).buffer;
      this.port.postMessage({ frame: out, level: Math.sqrt(this.sumSq / FRAME) }, [out]);
      this.fill = 0;
      this.sumSq = 0;
    }
  };

  constructor() {
    super();
    this.port.onmessage = (ev: MessageEvent<{ muted?: boolean }>) => {
      if (typeof ev.data?.muted === "boolean") this.muted = ev.data.muted;
    };
  }

  process(inputs: Float32Array[][]): boolean {
    const channel = inputs[0]?.[0];
    if (channel) this.down.push(channel, this.emit);
    return true;
  }
}

registerProcessor("pcm16-capture", CaptureProcessor);
