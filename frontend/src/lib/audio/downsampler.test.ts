import { describe, expect, it } from "vitest";
import { Downsampler } from "./downsampler";

function tone(freq: number, rate: number, seconds: number) {
  const n = Math.round(rate * seconds);
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) out[i] = 0.5 * Math.sin((2 * Math.PI * freq * i) / rate);
  return out;
}

function rms(xs: number[]) {
  return Math.sqrt(xs.reduce((s, x) => s + x * x, 0) / xs.length);
}

describe("downsampler 48 kHz -> 16 kHz", () => {
  it("produces one output sample per three inputs", () => {
    const out: number[] = [];
    new Downsampler(48_000).push(tone(440, 48_000, 1), (s) => out.push(s));
    expect(out.length).toBeGreaterThanOrEqual(15_999);
    expect(out.length).toBeLessThanOrEqual(16_001);
  });

  it("keeps speech-band energy", () => {
    const out: number[] = [];
    new Downsampler(48_000).push(tone(1000, 48_000, 0.5), (s) => out.push(s));
    expect(rms(out.slice(200))).toBeCloseTo(0.5 / Math.SQRT2, 1);
  });

  it("removes content above the new Nyquist instead of aliasing it", () => {
    const out: number[] = [];
    new Downsampler(48_000).push(tone(12_000, 48_000, 0.5), (s) => out.push(s));
    expect(rms(out.slice(200))).toBeLessThan(0.02);
  });

  it("handles 44.1 kHz input", () => {
    const out: number[] = [];
    new Downsampler(44_100).push(tone(500, 44_100, 1), (s) => out.push(s));
    expect(Math.abs(out.length - 16_000)).toBeLessThanOrEqual(2);
  });
});
