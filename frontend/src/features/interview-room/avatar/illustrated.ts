/**
 * Drives the illustrated interviewer (InterviewerArt.tsx).
 *
 * The avatar never owns audio. The playback queue plays the interviewer's
 * sentences and also connects them to `speechInput`; from there two things
 * read the signal:
 *  - HeadAudio (an AudioWorklet) turns it into mouth shapes (Oculus visemes),
 *    language-independent, so Uzbek speech moves the lips as well as English;
 *  - an AnalyserNode gives loudness, used to gate the mouth and, if HeadAudio
 *    cannot load, to drive it on its own.
 * A barge-in that stops the sound therefore stops the mouth in the same frame.
 */
import type { AvatarActivity, AvatarDriver, AvatarGesture } from "./types";

export interface IllustratedOptions {
  audioContext: AudioContext;
  reducedMotion: boolean;
}

// ------------------------------------------------------------------ mouth

interface MouthShape {
  open: number;
  wide: number;
  round: number;
}

/** How far each viseme opens, widens and rounds the mouth (0..1). */
const VISEMES: Record<string, MouthShape> = {
  viseme_aa: { open: 1.0, wide: 0.25, round: 0 },
  viseme_E: { open: 0.55, wide: 0.7, round: 0 },
  viseme_I: { open: 0.35, wide: 0.9, round: 0 },
  viseme_O: { open: 0.75, wide: 0, round: 0.85 },
  viseme_U: { open: 0.35, wide: 0, round: 1 },
  viseme_PP: { open: 0, wide: 0, round: 0.1 },
  viseme_SS: { open: 0.14, wide: 0.6, round: 0 },
  viseme_TH: { open: 0.22, wide: 0.3, round: 0 },
  viseme_DD: { open: 0.3, wide: 0.3, round: 0 },
  viseme_FF: { open: 0.12, wide: 0.3, round: 0 },
  viseme_kk: { open: 0.36, wide: 0.2, round: 0 },
  viseme_nn: { open: 0.2, wide: 0.3, round: 0 },
  viseme_RR: { open: 0.3, wide: 0, round: 0.45 },
  viseme_CH: { open: 0.3, wide: 0, round: 0.55 },
  viseme_sil: { open: 0, wide: 0, round: 0 },
};

const MOUTH_X = 400;
const MOUTH_Y = 242;

export function mouthPath(open: number, wide: number, round: number, smile: number) {
  const hw = 15 * (1 + 0.28 * wide - 0.38 * round);
  const lift = smile * 4;
  const lx = MOUTH_X - hw;
  const rx = MOUTH_X + hw;
  const ly = MOUTH_Y - lift;
  const top = MOUTH_Y - 1.5 - open * 3.5 - round * 1.5;
  const bottom = MOUTH_Y + 1.5 + open * 17 + round * 2.5;
  const c = hw * (0.58 - round * 0.12);
  const f = (n: number) => n.toFixed(2);
  const inner =
    `M${f(lx)} ${f(ly)} C${f(MOUTH_X - c)} ${f(top)} ${f(MOUTH_X + c)} ${f(top)} ${f(rx)} ${f(ly)} ` +
    `C${f(MOUTH_X + c * 1.12)} ${f(bottom)} ${f(MOUTH_X - c * 1.12)} ${f(bottom)} ${f(lx)} ${f(ly)}Z`;
  const closed = `M${f(lx)} ${f(ly)} Q${f(MOUTH_X)} ${f(MOUTH_Y + 1.5 + smile * 3)} ${f(rx)} ${f(ly)}`;
  return { inner, closed, top, isOpen: open > 0.06 };
}

// ------------------------------------------------------------------ arms

interface Arm {
  el: SVGGElement;
  x: number;
  y: number;
  rest: number;
  angle: number;
  target: number;
  sway: number;
}

const ELBOW_Y = 585;

// ------------------------------------------------------------------ helpers

function part<T extends SVGElement>(root: SVGSVGElement, name: string): T {
  const el = root.querySelector<T>(`[data-part="${name}"]`);
  if (!el) throw new Error(`interviewer art is missing part "${name}"`);
  return el;
}

/** Smooth, cheap pseudo-noise: a few incommensurate sines. */
function drift(t: number, seed: number) {
  return (
    Math.sin(t * 0.61 + seed) * 0.5 +
    Math.sin(t * 1.37 + seed * 2.1) * 0.3 +
    Math.sin(t * 2.71 + seed * 3.7) * 0.2
  );
}

function approach(current: number, target: number, dt: number, rate: number) {
  return current + (target - current) * (1 - Math.exp(-dt * rate));
}

async function loadLipReader(ctx: AudioContext) {
  try {
    const [{ HeadAudio }, worklet, model] = await Promise.all([
      import("@met4citizen/headaudio/modules/headaudio.mjs"),
      import("@met4citizen/headaudio/dist/headworklet.min.mjs?url"),
      import("@met4citizen/headaudio/dist/model-en-mixed.bin?url"),
    ]);
    await ctx.audioWorklet.addModule(worklet.default);
    const node = new HeadAudio(ctx, {
      visemeMinMs: 80,
      visemeRampMs: 70,
      // TTS output is clean: a plain energy gate, no silence calibration.
      parameterData: { vadMode: 1, vadGateActiveDb: -45, vadGateInactiveDb: -60, silMode: 0 },
    });
    await node.loadModel(model.default);
    return node;
  } catch {
    return null; // loudness alone still moves the mouth
  }
}

// ------------------------------------------------------------------ driver

export async function createIllustratedAvatar(
  svg: SVGSVGElement,
  { audioContext, reducedMotion }: IllustratedOptions,
): Promise<AvatarDriver> {
  const body = part<SVGGElement>(svg, "body");
  const head = part<SVGGElement>(svg, "head");
  const brows = part<SVGGElement>(svg, "brows");
  const eyes = part<SVGGElement>(svg, "eyes");
  const eyeL = part<SVGEllipseElement>(svg, "eye-left");
  const eyeR = part<SVGEllipseElement>(svg, "eye-right");
  const mouthInner = part<SVGPathElement>(svg, "mouth-inner");
  const mouthClip = part<SVGPathElement>(svg, "mouth-clip");
  const lips = part<SVGPathElement>(svg, "lips");
  const teeth = part<SVGRectElement>(svg, "teeth");

  const arms: [Arm, Arm] = [
    { el: part(svg, "arm-left"), x: 286, y: ELBOW_Y, rest: -62, angle: -62, target: -62, sway: 0 },
    { el: part(svg, "arm-right"), x: 514, y: ELBOW_Y, rest: 62, angle: 62, target: 62, sway: 0 },
  ];

  const speechInput = audioContext.createGain();
  const analyser = audioContext.createAnalyser();
  analyser.fftSize = 512;
  speechInput.connect(analyser);
  const samples = new Float32Array(analyser.fftSize);

  const lipReader = await loadLipReader(audioContext);
  const visemes: Record<string, number> = {};
  if (lipReader) {
    speechInput.connect(lipReader);
    lipReader.onvalue = (key, value) => {
      visemes[key] = value;
    };
  }

  let activity: AvatarActivity = "idle";
  let mouth = { open: 0, wide: 0, round: 0 };
  let smile = 0.15;
  let blinkUntil = 0;
  let nextBlink = performance.now() + 1800;
  let nodStart = -1;
  let gestureUntil = 0;
  let nextListenNod = 0;
  let gaze = { x: 0, y: 0 };
  let browLift = 0;
  let raf = 0;
  let last = performance.now();

  function loudness() {
    analyser.getFloatTimeDomainData(samples);
    let sum = 0;
    for (const s of samples) sum += s * s;
    const rms = Math.sqrt(sum / samples.length);
    return rms > 1e-5 ? 20 * Math.log10(rms) : -100;
  }

  function targetMouth(db: number): MouthShape {
    if (db < -52) return { open: 0, wide: 0, round: 0 };
    if (!lipReader) {
      const open = Math.min(1, Math.max(0, (db + 48) / 24));
      return { open, wide: 0.2, round: 0 };
    }
    let total = 0;
    const shape = { open: 0, wide: 0, round: 0 };
    for (const [key, v] of Object.entries(visemes)) {
      const m = VISEMES[key];
      if (!m || v <= 0) continue;
      total += v;
      shape.open += m.open * v;
      shape.wide += m.wide * v;
      shape.round += m.round * v;
    }
    if (total > 1) {
      shape.open /= total;
      shape.wide /= total;
      shape.round /= total;
    }
    return shape;
  }

  function setArms(left: number, right: number, sway = 0) {
    arms[0].target = left;
    arms[1].target = right;
    arms[0].sway = sway;
    arms[1].sway = sway;
  }

  function lowerArms() {
    setArms(arms[0].rest, arms[1].rest);
  }

  function frame(now: number) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const t = now / 1000;
    lipReader?.update(dt * 1000);

    // Mouth
    const db = loudness();
    const target = activity === "speaking" ? targetMouth(db) : { open: 0, wide: 0, round: 0 };
    mouth = {
      open: approach(mouth.open, target.open, dt, 28),
      wide: approach(mouth.wide, target.wide, dt, 20),
      round: approach(mouth.round, target.round, dt, 20),
    };
    const smileTarget = activity === "listening" ? 0.32 : activity === "speaking" ? 0.08 : 0.18;
    smile = approach(smile, smileTarget, dt, 3);
    const m = mouthPath(mouth.open, mouth.wide, mouth.round, smile);
    if (m.isOpen) {
      mouthInner.setAttribute("d", m.inner);
      mouthClip.setAttribute("d", m.inner);
      lips.setAttribute("d", m.inner);
      teeth.setAttribute("y", (m.top - 2).toFixed(2));
      teeth.setAttribute("height", (3 + mouth.open * 4.5).toFixed(2));
      mouthInner.style.opacity = "1";
      teeth.style.opacity = mouth.open > 0.16 ? "1" : "0";
    } else {
      lips.setAttribute("d", m.closed);
      mouthInner.style.opacity = "0";
      teeth.style.opacity = "0";
    }

    // Blink: quick close, slower open; sometimes a double blink.
    if (now >= nextBlink) {
      blinkUntil = now + 150;
      nextBlink = now + 2400 + Math.random() * 3600;
      if (Math.random() < 0.15) nextBlink = now + 320;
    }
    const lid = now < blinkUntil ? Math.abs((blinkUntil - now - 75) / 75) : 1;
    const ry = 0.7 + 6.3 * Math.min(1, Math.max(0, lid));
    eyeL.setAttribute("ry", ry.toFixed(2));
    eyeR.setAttribute("ry", ry.toFixed(2));

    // Gaze and brows by state.
    const gazeTarget =
      activity === "thinking" ? { x: 2.4, y: -2.2 } : { x: drift(t, 4) * 0.8, y: drift(t, 9) * 0.4 };
    gaze = { x: approach(gaze.x, gazeTarget.x, dt, 4), y: approach(gaze.y, gazeTarget.y, dt, 4) };
    eyes.setAttribute("transform", `translate(${gaze.x.toFixed(2)} ${gaze.y.toFixed(2)})`);
    const emphasis = activity === "speaking" ? Math.max(0, (db + 30) / 14) : 0;
    const browTarget = (activity === "thinking" ? 2.6 : activity === "listening" ? 1.2 : 0) + emphasis * 1.6;
    browLift = approach(browLift, browTarget, dt, 8);
    brows.setAttribute("transform", `translate(0 ${(-browLift).toFixed(2)})`);

    // Head: micro-motion, a listening tilt, nods.
    const amp = reducedMotion ? 0.3 : activity === "speaking" ? 1.6 : 0.9;
    let tilt = drift(t, 1) * amp + (activity === "listening" ? 2.6 : 0);
    let dy = drift(t, 2) * amp * 0.6;
    if (activity === "listening" && now > nextListenNod) {
      nodStart = now;
      nextListenNod = now + 3800 + Math.random() * 3800;
    }
    if (nodStart >= 0) {
      const p = (now - nodStart) / 520;
      if (p >= 1) nodStart = -1;
      else {
        const k = Math.sin(p * Math.PI);
        dy += k * 4;
        tilt -= k * 1.2;
      }
    }
    head.setAttribute("transform", `translate(0 ${dy.toFixed(2)}) rotate(${tilt.toFixed(2)} 400 268)`);

    // Breathing.
    const breath = reducedMotion ? 0 : Math.sin((t * Math.PI * 2) / 4.2) * 1.3;
    body.setAttribute("transform", `translate(0 ${breath.toFixed(2)})`);

    // Arms ease toward their targets, with a little sway while gesturing.
    if (gestureUntil && now > gestureUntil) {
      gestureUntil = 0;
      lowerArms();
    }
    for (const [i, arm] of arms.entries()) {
      const sway = arm.sway ? drift(t * 1.8, i * 5) * arm.sway : 0;
      arm.angle = approach(arm.angle, arm.target + sway, dt, 5.5);
      arm.el.setAttribute("transform", `translate(${arm.x} ${arm.y}) rotate(${arm.angle.toFixed(2)})`);
    }

    raf = requestAnimationFrame(frame);
  }
  raf = requestAnimationFrame(frame);

  function gestureFor(name: AvatarGesture, ms: number) {
    if (reducedMotion) return;
    gestureUntil = performance.now() + ms;
    switch (name) {
      case "handup":
        setArms(arms[0].rest, -4, 2);
        break;
      case "index":
        setArms(8, arms[1].rest, 2.5);
        break;
      case "ok":
        setArms(4, -4, 3);
        break;
      case "side":
        setArms(-14, 14, 2);
        break;
      case "shrug":
        setArms(-22, 22, 1);
        break;
    }
  }

  return {
    speechInput,
    setActivity(next) {
      if (next === activity) return;
      activity = next;
      if (next === "listening") nextListenNod = performance.now() + 1500;
      if (next !== "speaking" && gestureUntil === 0) lowerArms();
    },
    sentenceStarted() {
      if (reducedMotion || Math.random() > 0.72) return;
      const options: AvatarGesture[] = ["ok", "index", "handup", "ok", "side"];
      const pick = options[Math.floor(Math.random() * options.length)] ?? "ok";
      gestureFor(pick, 1800 + Math.random() * 1400);
    },
    nod() {
      nodStart = performance.now();
    },
    gesture(name) {
      gestureFor(name, 2200);
    },
    dispose() {
      cancelAnimationFrame(raf);
      speechInput.disconnect();
      analyser.disconnect();
      lipReader?.disconnect();
    },
  };
}
