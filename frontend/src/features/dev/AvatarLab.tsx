import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { InterviewerArt } from "@/features/interview-room/avatar/InterviewerArt";
import { createIllustratedAvatar } from "@/features/interview-room/avatar/illustrated";
import type { AvatarActivity, AvatarDriver } from "@/features/interview-room/avatar/types";
import speechUrl from "./assets/speech-ru.wav?url";

const STATES: { id: AvatarActivity; label: string }[] = [
  { id: "idle", label: "Ждёт" },
  { id: "listening", label: "Слушает" },
  { id: "thinking", label: "Думает" },
];

/** Dev bench for the interviewer: speak a sample, switch states, nod, gesture. */
export function AvatarLab() {
  const artRef = useRef<SVGSVGElement>(null);
  const driverRef = useRef<AvatarDriver | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const [activity, setActivity] = useState<AvatarActivity>("idle");
  const [speaking, setSpeaking] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const ctx = new AudioContext();
    ctxRef.current = ctx;
    const svg = artRef.current;
    if (!svg) return;
    void createIllustratedAvatar(svg, {
      audioContext: ctx,
      reducedMotion: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    }).then((driver) => {
      if (cancelled) driver.dispose();
      else driverRef.current = driver;
    });
    return () => {
      cancelled = true;
      driverRef.current?.dispose();
      driverRef.current = null;
      void ctx.close();
    };
  }, []);

  function choose(next: AvatarActivity) {
    setActivity(next);
    driverRef.current?.setActivity(next);
  }

  async function speak() {
    const ctx = ctxRef.current;
    const driver = driverRef.current;
    if (!ctx || !driver) return;
    await ctx.resume();
    const data = await (await fetch(speechUrl)).arrayBuffer();
    const buffer = await ctx.decodeAudioData(data);
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);
    source.connect(driver.speechInput);
    driver.setActivity("speaking");
    driver.sentenceStarted();
    setSpeaking(true);
    const again = window.setInterval(() => driver.sentenceStarted(), 2600);
    source.onended = () => {
      window.clearInterval(again);
      setSpeaking(false);
      choose("listening");
    };
    source.start();
  }

  const button =
    "rounded-full border border-line-strong bg-surface px-5 py-2.5 transition-colors hover:bg-sunken disabled:opacity-40";

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <div className="flex items-baseline justify-between">
        <h1 className="font-serif text-3xl font-medium">Интервьюер</h1>
        <Link to="/dev" className="text-sm text-rose-deep hover:underline">
          В мастерскую
        </Link>
      </div>

      <div className="relative mt-6 aspect-video overflow-hidden rounded-tile">
        <InterviewerArt ref={artRef} className="absolute inset-0 size-full" title="AI-интервьюер" />
        <span className="absolute left-4 top-4 rounded-full bg-surface/85 px-3 py-1 text-sm text-ink backdrop-blur">
          AI-интервьюер
        </span>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button
          disabled={speaking}
          onClick={speak}
          className="rounded-full bg-rose px-5 py-2.5 font-medium text-ink transition-colors hover:bg-[#c08690] disabled:opacity-40"
        >
          Сказать фразу
        </button>
        <button className={button} onClick={() => driverRef.current?.nod()}>
          Кивнуть
        </button>
        <button className={button} onClick={() => driverRef.current?.gesture("ok")}>
          Жест руками
        </button>
        <button className={button} onClick={() => driverRef.current?.gesture("shrug")}>
          Развести руками
        </button>
        <span className="mx-2 h-6 w-px bg-line" aria-hidden />
        {STATES.map((s) => (
          <button
            key={s.id}
            onClick={() => choose(s.id)}
            aria-pressed={activity === s.id}
            className={`${button} aria-pressed:border-rose aria-pressed:bg-rose-soft`}
          >
            {s.label}
          </button>
        ))}
      </div>
    </main>
  );
}
