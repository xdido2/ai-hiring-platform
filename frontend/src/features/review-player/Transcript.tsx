import { memo, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Turn } from "@/api/types";
import { Switch } from "@/components/ui/checkbox";
import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/cn";
import { formatMs } from "@/lib/format";
import { useFocusTurn, usePlayback, usePlaybackMs } from "./playback";

const KNOWN_FLAGS = new Set([
  "resumed", "mode_switch", "incomplete", "unintelligible", "continued", "stt_gap", "audio_missing", "tts_degraded",
  "language_mismatch", "stt_timeout", "fallback_question", "llm_truncated", "interrupted", "safety_block", "injection_attempt",
]);

function activeIndex(turns: Turn[], ms: number) {
  let found = -1;
  for (let i = 0; i < turns.length; i++) {
    const t = turns[i]!;
    if (t.speaker === "system") continue;
    if (t.started_ms <= ms) found = i;
    else break;
  }
  return found;
}

/** Transcript synced to the recording (FR-G-04): it follows the audio, a click seeks. */
export function Transcript({ turns }: { turns: Turn[] }) {
  const { t } = useTranslation();
  const store = usePlayback();
  const ms = usePlaybackMs();
  const focus = useFocusTurn();
  const [follow, setFollow] = useState(true);
  const list = useRef<HTMLOListElement>(null);
  const active = store.hasAudio() ? activeIndex(turns, ms) : -1;
  const focused = focus !== null ? turns.findIndex((x) => x.turn_index === focus) : -1;
  const target = focused >= 0 ? focused : active;

  useEffect(() => {
    if (!follow || target < 0 || !list.current) return;
    const el = list.current.children[target] as HTMLElement | undefined;
    if (!el) return;
    const box = list.current.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    if (r.top < box.top + 8 || r.bottom > box.bottom - 8) {
      list.current.scrollTo({ top: el.offsetTop - list.current.offsetTop - 24, behavior: "smooth" });
    }
  }, [target, follow]);

  return (
    <section className="flex min-h-0 flex-col">
      <div className="flex items-center justify-between pb-3">
        <h2 className="font-serif text-xl font-medium">{t("player.transcript")}</h2>
        {store.hasAudio() && (
          <label className="flex items-center gap-2 text-sm text-ink-soft">
            {t("player.follow")}
            <Switch checked={follow} onCheckedChange={setFollow} />
          </label>
        )}
      </div>
      <ol ref={list} className="flex max-h-[calc(100dvh-22rem)] min-h-64 flex-col gap-1 overflow-y-auto pr-2">
        {turns.map((turn, i) => (
          <TurnLine
            key={turn.id}
            turn={turn}
            active={i === active}
            focused={i === focused}
            ms={i === active ? ms : null}
            onSeek={() => store.seek(turn.started_ms, { turnIndex: turn.turn_index })}
          />
        ))}
      </ol>
    </section>
  );
}

const TurnLine = memo(function TurnLine({
  turn,
  active,
  focused,
  ms,
  onSeek,
}: {
  turn: Turn;
  active: boolean;
  focused: boolean;
  ms: number | null;
  onSeek: () => void;
}) {
  const { t } = useTranslation();
  const flags = Object.entries(turn.flags ?? {})
    .filter(([k, v]) => v && KNOWN_FLAGS.has(k))
    .map(([k]) => k);

  if (turn.speaker === "system") {
    return (
      <li className="py-1.5 text-center text-sm text-ink-faint">
        {turn.text ?? flags.map((f) => t(`player.flags.${f}` as "player.flags.resumed")).join(", ")}
      </li>
    );
  }

  const lowConfidence = turn.stt_confidence !== null && Number(turn.stt_confidence) < 0.6;
  const isCandidate = turn.speaker === "candidate";
  const text = turn.text ?? "";

  return (
    <li>
      <button
        onClick={onSeek}
        className={cn(
          "group w-full rounded-field px-3 py-2.5 text-left transition-colors",
          active ? "bg-surface" : "hover:bg-surface/60",
          focused && "ring-2 ring-olive",
        )}
      >
        <div className="flex items-baseline gap-2 text-sm">
          <span className={cn("font-medium", isCandidate ? "text-rose-deep" : "text-sky-deep")}>{t(`enums.speaker.${turn.speaker}`)}</span>
          <span className="text-ink-faint tabular">{formatMs(turn.started_ms)}</span>
          {flags.map((f) => (
            <Tooltip key={f} content={t(`player.flags.${f}` as "player.flags.resumed")}>
              <span className="rounded-full bg-honey-soft px-2 text-honey-deep">{t(`player.flags.${f}` as "player.flags.resumed")}</span>
            </Tooltip>
          ))}
          {lowConfidence && <span className="rounded-full bg-sunken px-2 text-ink-soft">{t("player.lowConfidence")}</span>}
        </div>
        <p className={cn("mt-1 leading-relaxed", isCandidate ? "text-ink" : "text-ink-soft")}>
          {isCandidate && turn.words && ms !== null ? (
            <Words words={turn.words} ms={ms} />
          ) : text ? (
            text
          ) : turn.was_interrupted ? (
            <span className="text-sm italic text-ink-faint">{t("player.interrupted")}</span>
          ) : null}
          {turn.was_interrupted && (
            <Tooltip content={t("player.interrupted")}>
              <span className="ml-1 cursor-help text-clay-deep">⟋</span>
            </Tooltip>
          )}
        </p>
      </button>
    </li>
  );
});

function Words({ words, ms }: { words: { w: string; s: number; e: number }[]; ms: number }) {
  return (
    <>
      {words.map((w, i) => (
        <span key={i} className={cn("rounded-[4px] transition-colors", ms >= w.s && ms < w.e + 120 && "bg-rose-soft")}>
          {w.w}
          {i < words.length - 1 ? " " : ""}
        </span>
      ))}
    </>
  );
}
