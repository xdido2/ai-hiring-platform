/**
 * Native-rate float audio -> 16 kHz samples: a windowed-sinc (Blackman)
 * low-pass at 7.2 kHz against aliasing, then fractional decimation with
 * linear interpolation between filtered samples. Pure, so it is unit-tested;
 * the capture worklet runs it on the audio thread.
 */
const TAPS = 31;

function lowpass(cutoffHz: number, rate: number): Float32Array {
  const h = new Float32Array(TAPS);
  const fc = cutoffHz / rate;
  const mid = (TAPS - 1) / 2;
  let sum = 0;
  for (let i = 0; i < TAPS; i++) {
    const x = i - mid;
    const sinc = x === 0 ? 2 * fc : Math.sin(2 * Math.PI * fc * x) / (Math.PI * x);
    const w = 0.42 - 0.5 * Math.cos((2 * Math.PI * i) / (TAPS - 1)) + 0.08 * Math.cos((4 * Math.PI * i) / (TAPS - 1));
    h[i] = sinc * w;
    sum += h[i]!;
  }
  for (let i = 0; i < TAPS; i++) h[i]! /= sum;
  return h;
}

export class Downsampler {
  private readonly step: number;
  private readonly taps: Float32Array | null;
  private readonly history = new Float32Array(TAPS);
  private hpos = 0;
  private prev = 0;
  private pos = 0;

  constructor(inputRate: number, outputRate = 16_000) {
    this.step = inputRate / outputRate;
    this.taps = inputRate > outputRate ? lowpass(outputRate * 0.45, inputRate) : null;
  }

  private filter(x: number): number {
    if (!this.taps) return x;
    this.history[this.hpos] = x;
    this.hpos = (this.hpos + 1) % TAPS;
    let acc = 0;
    let j = this.hpos;
    for (let i = 0; i < TAPS; i++) {
      acc += this.taps[i]! * this.history[j]!;
      j = (j + 1) % TAPS;
    }
    return acc;
  }

  /** Feed input samples; `emit` receives every output sample, in order. */
  push(input: Float32Array, emit: (sample: number) => void) {
    for (let i = 0; i < input.length; i++) {
      const cur = this.filter(input[i]!);
      while (this.pos < 1) {
        emit(this.prev + (cur - this.prev) * this.pos);
        this.pos += this.step;
      }
      this.pos -= 1;
      this.prev = cur;
    }
  }
}
