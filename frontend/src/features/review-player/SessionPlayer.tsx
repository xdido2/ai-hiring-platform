import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import WaveSurfer from "wavesurfer.js";
import RegionsPlugin from "wavesurfer.js/dist/plugins/regions.esm.js";
import { Pause, Play, RotateCcw, RotateCw } from "lucide-react";
import { fetchRecording } from "@/api/staff";
import type { ScorecardSession, Turn } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { formatMs } from "@/lib/format";
import { viaOrigin } from "@/lib/storage-url";
import { cn } from "@/lib/cn";
import { usePlayback, usePlaybackMs, usePlaybackSpan } from "./playback";

const SPEEDS = [1, 1.25, 1.5, 2];

/**
 * The full-session recording (Ogg/Opus mixed by the worker). The presigned
 * URL lives 300 s, so the file is fetched once into a blob: seeking an hour
 * later never hits an expired URL. Decoded at 8 kHz to keep a 30-minute
 * waveform near 60 MB of memory.
 */
export function SessionPlayer({ session, turns }: { session: ScorecardSession; turns: Turn[] }) {
  const { t } = useTranslation();
  const store = usePlayback();
  const ms = usePlaybackMs();
  const span = usePlaybackSpan();
  const container = useRef<HTMLDivElement>(null);
  const ws = useRef<WaveSurfer | null>(null);
  const regions = useRef<ReturnType<typeof RegionsPlugin.create> | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [duration, setDuration] = useState((session.recording_duration_ms ?? 0) / 1000);
  const ready = session.recording_status === "ready";

  useEffect(() => {
    if (!ready || !container.current) return;
    let cancelled = false;
    const wave = WaveSurfer.create({
      container: container.current,
      height: 64,
      waveColor: "#dbc7c4",
      progressColor: "#9e5a66",
      cursorColor: "#3a2e30",
      cursorWidth: 1.5,
      barWidth: 2,
      barGap: 2,
      barRadius: 2,
      normalize: true,
      sampleRate: 8000,
      dragToSeek: true,
    });
    const plugin = wave.registerPlugin(RegionsPlugin.create());
    ws.current = wave;
    regions.current = plugin;
    wave.on("ready", (d) => {
      setDuration(d);
      setState("ready");
    });
    wave.on("timeupdate", (time) => store.setMs(time * 1000));
    wave.on("play", () => setPlaying(true));
    wave.on("pause", () => setPlaying(false));
    wave.on("finish", () => setPlaying(false));
    wave.on("error", () => setState("failed"));
    store.attach({
      seek(at, play) {
        wave.setTime(at / 1000);
        if (play) void wave.play();
      },
    });

    void (async () => {
      try {
        const { url } = await fetchRecording(session.id);
        const res = await fetch(viaOrigin(url));
        if (!res.ok) throw new Error(String(res.status));
        const blob = await res.blob();
        if (!cancelled) await wave.loadBlob(blob);
      } catch (e) {
        if (!cancelled && !(e instanceof DOMException && e.name === "AbortError")) setState("failed");
      }
    })();

    return () => {
      cancelled = true;
      store.attach(null);
      wave.destroy();
      ws.current = null;
      regions.current = null;
    };
  }, [ready, session.id, store]);

  // Candidate speech as quiet bands, so the waveform reads like a conversation.
  useEffect(() => {
    const plugin = regions.current;
    if (!plugin || state !== "ready") return;
    plugin.clearRegions();
    for (const turn of turns) {
      if (turn.speaker !== "candidate" || turn.ended_ms === null) continue;
      plugin.addRegion({ start: turn.started_ms / 1000, end: turn.ended_ms / 1000, color: "rgba(201,145,154,0.16)", drag: false, resize: false });
    }
    if (span && span.end !== null) {
      plugin.addRegion({ start: span.start / 1000, end: span.end / 1000, color: "rgba(154,166,122,0.35)", drag: false, resize: false });
    }
  }, [turns, state, span]);

  useEffect(() => {
    ws.current?.setPlaybackRate(speed, true);
  }, [speed]);

  if (session.effective_mode === "text" && session.recording_status !== "ready") {
    return <p className="rounded-panel bg-surface px-4 py-3 text-sm text-ink-soft">{t("player.textMode")}</p>;
  }
  if (session.recording_status === "failed") return <PlayerShell note={t("player.failed")} tone="clay" />;
  if (!ready) {
    return <PlayerShell note={t("player.notReady", { status: t(`enums.recording.${session.recording_status}`).toLowerCase() })} busy />;
  }

  const skip = (delta: number) => {
    const wave = ws.current;
    if (wave) wave.setTime(Math.max(0, Math.min(wave.getDuration(), wave.getCurrentTime() + delta)));
  };

  return (
    <section aria-label={t("player.title")} className="rounded-panel bg-surface p-4">
      <div className="relative">
        <div ref={container} className={cn("transition-opacity", state !== "ready" && "opacity-30")} />
        {state === "loading" && (
          <div className="absolute inset-0 grid place-items-center">
            <Spinner className="text-ink-soft" />
          </div>
        )}
        {state === "failed" && <p className="absolute inset-0 grid place-items-center text-sm text-clay-deep">{t("player.loadFailed")}</p>}
      </div>
      <div className="mt-3 flex items-center gap-2">
        <Button
          size="icon"
          variant="primary"
          disabled={state !== "ready"}
          onClick={() => void ws.current?.playPause()}
          aria-label={playing ? t("player.pause") : t("player.play")}
        >
          {playing ? <Pause /> : <Play className="translate-x-px" />}
        </Button>
        <Button size="icon-sm" variant="quiet" disabled={state !== "ready"} onClick={() => skip(-10)} aria-label={t("player.back10")}>
          <RotateCcw />
        </Button>
        <Button size="icon-sm" variant="quiet" disabled={state !== "ready"} onClick={() => skip(10)} aria-label={t("player.fwd10")}>
          <RotateCw />
        </Button>
        <span className="ml-1 text-sm text-ink-soft tabular">
          {formatMs(ms)} / {formatMs(duration * 1000)}
        </span>
        <div className="ml-auto flex rounded-full bg-sunken p-0.5" role="radiogroup" aria-label={t("player.speed")}>
          {SPEEDS.map((s) => (
            <button
              key={s}
              role="radio"
              aria-checked={speed === s}
              onClick={() => setSpeed(s)}
              className={cn("rounded-full px-2 py-0.5 text-sm tabular", speed === s ? "bg-surface text-ink" : "text-ink-soft")}
            >
              {s}×
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}

function PlayerShell({ note, tone, busy }: { note: string; tone?: "clay"; busy?: boolean }) {
  return (
    <section className="rounded-panel bg-surface p-4">
      <div className="flex h-16 items-end gap-[3px] opacity-40" aria-hidden>
        {Array.from({ length: 64 }, (_, i) => (
          <span key={i} className="w-[3px] rounded-full bg-line-strong" style={{ height: `${18 + ((i * 37) % 70)}%` }} />
        ))}
      </div>
      <p className={cn("mt-3 flex items-center gap-2 text-sm", tone === "clay" ? "text-clay-deep" : "text-ink-soft")}>
        {busy && <Spinner className="size-3.5" />}
        {note}
      </p>
    </section>
  );
}
