import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Check, Mic, Volume2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { AUDIO_CONSTRAINTS } from "@/lib/audio/mic";
import { cn } from "@/lib/cn";

type MicState = "idle" | "asking" | "live" | "denied" | "missing" | "unsupported";

export function audioSupported() {
  return typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && "AudioWorkletNode" in window && "WebSocket" in window;
}

/**
 * EC-M-01..04: permission, a device, a real level reading and audible
 * playback, before the room loads. Nothing is recorded or sent: the stream
 * is closed as soon as the check passes.
 */
export function DeviceCheck({ onReady, onUseText }: { onReady: () => void; onUseText: () => void }) {
  const { t } = useTranslation();
  const [mic, setMic] = useState<MicState>(audioSupported() ? "idle" : "unsupported");
  const [level, setLevel] = useState(0);
  const [heardUs, setHeardUs] = useState(false);
  const [toneHeard, setToneHeard] = useState(false);
  const [tonePlayed, setTonePlayed] = useState(false);
  const cleanup = useRef<() => void>(() => {});

  useEffect(() => () => cleanup.current(), []);

  async function ask() {
    setMic("asking");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: AUDIO_CONSTRAINTS });
      const ctx = new AudioContext();
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);
      const buf = new Float32Array(analyser.fftSize);
      let raf = 0;
      let loudFor = 0;
      let last = performance.now();
      const loop = (now: number) => {
        analyser.getFloatTimeDomainData(buf);
        let sum = 0;
        for (const v of buf) sum += v * v;
        const rms = Math.sqrt(sum / buf.length);
        setLevel(rms);
        if (rms > 0.02) loudFor += now - last;
        last = now;
        if (loudFor > 350) setHeardUs(true);
        raf = requestAnimationFrame(loop);
      };
      raf = requestAnimationFrame(loop);
      cleanup.current = () => {
        cancelAnimationFrame(raf);
        stream.getTracks().forEach((tr) => tr.stop());
        void ctx.close();
      };
      setMic("live");
    } catch (e) {
      const name = e instanceof DOMException ? e.name : "";
      setMic(name === "NotFoundError" || name === "OverconstrainedError" || name === "NotReadableError" ? "missing" : "denied");
    }
  }

  function playTone() {
    const ctx = new AudioContext();
    const gain = ctx.createGain();
    gain.connect(ctx.destination);
    const t0 = ctx.currentTime + 0.05;
    [523.25, 659.25].forEach((f, i) => {
      const osc = ctx.createOscillator();
      osc.type = "sine";
      osc.frequency.value = f;
      osc.connect(gain);
      osc.start(t0 + i * 0.22);
      osc.stop(t0 + i * 0.22 + 0.32);
    });
    gain.gain.setValueAtTime(0.0001, t0);
    gain.gain.exponentialRampToValueAtTime(0.18, t0 + 0.04);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.8);
    window.setTimeout(() => void ctx.close(), 1200);
    setTonePlayed(true);
  }

  const ready = heardUs && toneHeard;

  function finish() {
    cleanup.current();
    cleanup.current = () => {};
    onReady();
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h2 className="font-serif text-2xl font-medium">{t("candidate.device.title")}</h2>
        <p className="mt-1.5 text-ink-soft">{t("candidate.device.lead")}</p>
      </div>

      {mic === "unsupported" || mic === "denied" || mic === "missing" ? (
        <div className="flex flex-col items-start gap-4 rounded-panel bg-honey-soft px-5 py-4 text-honey-deep">
          <p>{mic === "unsupported" ? t("candidate.device.unsupported") : mic === "denied" ? t("candidate.device.denied") : t("candidate.device.noDevice")}</p>
          <div className="flex flex-wrap gap-3">
            {mic !== "unsupported" && (
              <Button variant="secondary" onClick={() => void ask()}>
                {t("candidate.device.again")}
              </Button>
            )}
            <Button variant="primary" onClick={onUseText}>
              {t("candidate.device.useText")}
            </Button>
          </div>
        </div>
      ) : (
        <ol className="flex flex-col gap-3">
          <li className="flex items-center gap-4 rounded-panel bg-surface p-4">
            <StepMark done={heardUs} icon={<Mic className="size-4" />} />
            <div className="min-w-0 flex-1">
              {mic === "live" ? (
                <>
                  <p className="font-medium">{heardUs ? t("candidate.device.levelOk") : t("candidate.device.speak")}</p>
                  <div className="mt-2 h-2 overflow-hidden rounded-full bg-sunken" aria-hidden>
                    <div className={cn("h-full rounded-full transition-[width] duration-75", heardUs ? "bg-olive" : "bg-rose")} style={{ width: `${Math.min(100, level * 900)}%` }} />
                  </div>
                </>
              ) : (
                <Button variant="primary" pending={mic === "asking"} onClick={() => void ask()}>
                  {t("candidate.device.allow")}
                </Button>
              )}
            </div>
          </li>
          <li className="flex items-center gap-4 rounded-panel bg-surface p-4">
            <StepMark done={toneHeard} icon={<Volume2 className="size-4" />} />
            <div className="flex flex-1 flex-wrap items-center gap-3">
              <Button variant="secondary" onClick={playTone}>
                {t("candidate.device.playback")}
              </Button>
              {tonePlayed && !toneHeard && (
                <Button variant="olive" onClick={() => setToneHeard(true)}>
                  {t("candidate.device.heard")}
                </Button>
              )}
              {!tonePlayed && <span className="text-sm text-ink-soft">{t("candidate.device.playbackHint")}</span>}
            </div>
          </li>
        </ol>
      )}

      {mic !== "unsupported" && mic !== "denied" && mic !== "missing" && (
        <div className="flex flex-wrap items-center gap-4">
          <Button variant="primary" size="lg" disabled={!ready} onClick={finish}>
            {ready ? t("candidate.device.ready") : t("common.continue")}
          </Button>
          <Button variant="link" onClick={onUseText}>
            {t("candidate.device.useText")}
          </Button>
        </div>
      )}
    </div>
  );
}

function StepMark({ done, icon }: { done: boolean; icon: React.ReactNode }) {
  return (
    <span className={cn("grid size-9 shrink-0 place-items-center rounded-full transition-colors", done ? "bg-olive text-white" : "bg-sunken text-ink-soft")}>
      {done ? <Check className="size-4" strokeWidth={3} /> : icon}
    </span>
  );
}
