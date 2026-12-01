import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useStore } from "zustand";
import { Captions, MessageSquareText, Mic, MicOff, PhoneOff, Repeat2, Type, Video, VideoOff } from "lucide-react";
import type { InterviewMode } from "@/api/types";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/cn";
import { formatMs } from "@/lib/format";
import { InterviewerArt } from "./avatar/InterviewerArt";
import { createIllustratedAvatar } from "./avatar/illustrated";
import type { AvatarDriver } from "./avatar/types";
import { createController, type Controller } from "./controller";
import type { ChatTurn, EndInfo, RoomState } from "./state";

interface Props {
  audioContext: AudioContext;
  mode: InterviewMode;
  jobTitle: string;
  token: () => string | null;
  renewToken: () => Promise<string | null>;
  onEnded: (end: EndInfo | null, phase: RoomState["phase"]) => void;
}

/** Owns exactly one controller (and so one socket) for the life of the room. */
function useController(props: Props) {
  const [controller, setController] = useState<Controller | null>(null);
  const { audioContext, mode, token, renewToken } = props;
  useEffect(() => {
    const c = createController({ audioContext, mode, token, renewToken });
    // Deferred start: React StrictMode mounts, unmounts and remounts in dev;
    // the first mount is cancelled before it ever opens a socket.
    const timer = window.setTimeout(() => {
      setController(c);
      c.start();
    }, 0);
    return () => {
      window.clearTimeout(timer);
      c.dispose();
    };
  }, [audioContext, mode, token, renewToken]);
  return controller;
}

export function InterviewRoom(props: Props) {
  const controller = useController(props);
  if (!controller) return <div className="min-h-dvh bg-stage" />;
  return <Room {...props} controller={controller} />;
}

function Room({ controller, jobTitle, audioContext, onEnded }: Props & { controller: Controller }) {
  const { t } = useTranslation();
  const s = useStore(controller.store);
  const [captions, setCaptions] = useState(true);
  const [camera, setCamera] = useState(false);
  const [panel, setPanel] = useState(false);
  const [confirm, setConfirm] = useState<"end" | "text" | null>(null);
  const startedAt = useRef<number | null>(null);
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (s.phase === "live" && startedAt.current === null) startedAt.current = Date.now();
  }, [s.phase]);
  useEffect(() => {
    const id = window.setInterval(() => {
      if (startedAt.current !== null) setElapsed(Date.now() - startedAt.current);
    }, 1000);
    return () => window.clearInterval(id);
  }, []);
  useEffect(() => {
    if (s.phase === "ended" || s.phase === "elsewhere" || s.phase === "failed") onEnded(s.end, s.phase);
  }, [s.phase, s.end, onEnded]);

  const voice = s.mode === "voice";

  return (
    <div className="flex h-dvh min-h-[36rem] flex-col overflow-hidden bg-stage text-[#f4ecea] animate-[room-enter_700ms_var(--ease-soft)]">
      <header className="flex items-center gap-6 px-6 py-4">
        <h1 className="min-w-0 truncate font-serif text-lg">{jobTitle}</h1>
        <div className="ml-auto flex items-center gap-5 text-sm text-[#cbbcbe]">
          <span className="flex items-center gap-2">
            <span
              aria-hidden
              className={cn(
                "size-2 rounded-full",
                s.phase === "live" ? "bg-olive" : s.phase === "reconnecting" ? "animate-pulse bg-honey" : "bg-[#7d6e70]",
              )}
            />
            {s.phase === "reconnecting" ? t("room.reconnecting") : s.phase === "connecting" ? t("room.connecting") : t("room.elapsed", { time: formatMs(elapsed) })}
          </span>
          <LanguageSwitch tone="dark" />
        </div>
      </header>

      <main className={cn("flex min-h-0 flex-1 gap-5 px-6 pb-4", !voice && "lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]")}>
        <div className={cn("relative flex min-h-0 min-w-0 flex-1 flex-col items-center", voice ? "justify-center" : "justify-start")}>
          <InterviewerTile controller={controller} audioContext={audioContext} state={s} captions={captions && voice} compact={!voice} />
          {voice && <SelfTile level={s.micLevel} muted={s.muted} camera={camera} />}
        </div>
        {!voice && (
          <ChatPanel turns={s.turns} activity={s.activity} disabled={s.phase !== "live" || s.utterance?.kind === "closing"} onSend={controller.sendText} />
        )}
        {voice && panel && <TranscriptPanel turns={s.turns} onClose={() => setPanel(false)} />}
      </main>

      {s.notice && s.notice !== "mode_switched" && (
        <div className="mx-auto mb-3 flex max-w-2xl items-center gap-4 rounded-panel bg-honey-soft px-5 py-3 text-honey-deep">
          <span>{t(`room.notices.${s.notice as "slow"}`, { defaultValue: s.notice })}</span>
          {voice && (s.notice === "slow" || s.notice === "micLost") && (
            <Button size="sm" variant="secondary" onClick={() => setConfirm("text")}>
              {t("room.controls.toText")}
            </Button>
          )}
        </div>
      )}

      <footer className="flex items-center justify-center gap-3 px-6 pb-6 pt-2">
        {voice && (
          <ControlButton
            label={s.muted ? t("room.controls.micOff") : t("room.controls.mic")}
            active={!s.muted}
            onClick={() => controller.setMuted(!s.muted)}
            icon={s.muted ? <MicOff /> : <Mic />}
          />
        )}
        {voice && (
          <ControlButton
            label={camera ? t("room.controls.camera") : t("room.controls.cameraOff")}
            active={camera}
            onClick={() => setCamera((c) => !c)}
            icon={camera ? <Video /> : <VideoOff />}
            hint={t("room.cameraNote")}
          />
        )}
        {voice && <ControlButton label={t("room.controls.captions")} active={captions} onClick={() => setCaptions((c) => !c)} icon={<Captions />} />}
        <ControlButton label={t("room.controls.repeat")} onClick={controller.repeat} icon={<Repeat2 />} disabled={s.phase !== "live"} />
        {voice && <ControlButton label={t("room.controls.toText")} onClick={() => setConfirm("text")} icon={<Type />} disabled={s.phase !== "live"} />}
        {voice && <ControlButton label={t("room.controls.transcript")} active={panel} onClick={() => setPanel((p) => !p)} icon={<MessageSquareText />} />}
        <ControlButton label={t("room.controls.end")} tone="end" onClick={() => setConfirm("end")} icon={<PhoneOff />} disabled={s.phase !== "live"} />
      </footer>

      <Dialog open={confirm !== null} onOpenChange={(o) => !o && setConfirm(null)}>
        {confirm && (
          <DialogContent
            title={confirm === "end" ? t("room.endTitle") : t("room.toTextTitle")}
            description={confirm === "end" ? t("room.endLead") : t("room.toTextLead")}
            closeLabel={t("common.close")}
            footer={
              <>
                <DialogClose asChild>
                  <Button>{t("room.keepGoing")}</Button>
                </DialogClose>
                <Button
                  variant={confirm === "end" ? "danger" : "primary"}
                  onClick={() => {
                    if (confirm === "end") controller.stop();
                    else controller.switchToText();
                    setConfirm(null);
                  }}
                >
                  {confirm === "end" ? t("room.endConfirm") : t("room.controls.toText")}
                </Button>
              </>
            }
          >
            <span />
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}

function ControlButton({
  label,
  icon,
  onClick,
  active,
  tone,
  disabled,
  hint,
}: {
  label: string;
  icon: ReactNode;
  onClick: () => void;
  active?: boolean;
  tone?: "end";
  disabled?: boolean;
  hint?: string;
}) {
  const button = (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={active}
      className="group flex w-[5.5rem] flex-col items-center gap-1.5 text-[0.78rem] text-[#cbbcbe] disabled:opacity-40"
    >
      <span
        className={cn(
          "grid size-12 place-items-center rounded-full transition-colors [&_svg]:size-5",
          tone === "end"
            ? "bg-clay text-white group-hover:bg-[#b97a6d]"
            : active
              ? "bg-[#f4ecea] text-ink group-hover:bg-white"
              : "bg-[#463a3c] text-[#f4ecea] group-hover:bg-[#54474a]",
        )}
      >
        {icon}
      </span>
      <span className="leading-tight">{label}</span>
    </button>
  );
  return hint ? <Tooltip content={hint}>{button}</Tooltip> : button;
}

function InterviewerTile({
  controller,
  audioContext,
  state,
  captions,
  compact,
}: {
  controller: Controller;
  audioContext: AudioContext;
  state: RoomState;
  captions: boolean;
  compact: boolean;
}) {
  const { t } = useTranslation();
  const art = useRef<SVGSVGElement>(null);
  const driver = useRef<AvatarDriver | null>(null);
  // "No silence over 2 s" (ec §1): the thinking label appears once this
  // particular thinking spell has lasted two seconds.
  const [longSince, setLongSince] = useState<number | null>(null);

  useEffect(() => {
    const svg = art.current;
    if (!svg) return;
    let cancelled = false;
    void createIllustratedAvatar(svg, {
      audioContext,
      reducedMotion: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    }).then((d) => {
      if (cancelled) return d.dispose();
      driver.current = d;
      controller.attachAvatar(d);
    });
    return () => {
      cancelled = true;
      controller.attachAvatar(null);
      driver.current?.dispose();
      driver.current = null;
    };
  }, [audioContext, controller]);

  useEffect(() => {
    const a = state.activity;
    driver.current?.setActivity(a === "waiting" ? "idle" : a);
  }, [state.activity]);

  useEffect(() => {
    if (state.activity !== "thinking") return;
    const since = state.activitySince;
    const id = window.setTimeout(() => setLongSince(since), Math.max(0, 2000 - (Date.now() - since)));
    return () => window.clearTimeout(id);
  }, [state.activity, state.activitySince]);

  const thinkingLong = state.activity === "thinking" && longSince === state.activitySince;
  const label =
    state.activity === "speaking"
      ? state.mode === "text"
        ? t("room.states.typing")
        : t("room.states.speaking")
      : state.activity === "listening"
        ? t("room.states.listening")
        : thinkingLong
          ? t("room.states.thinking")
          : state.activity === "waiting"
            ? t("room.states.waiting")
            : null;

  return (
    <div className={cn("relative w-full overflow-hidden rounded-tile bg-[#efe2df]", compact ? "aspect-[4/3] max-w-2xl" : "aspect-video max-h-[calc(100dvh-15rem)] max-w-[min(100%,calc((100dvh-15rem)*16/9))]")}>
      <InterviewerArt ref={art} className="absolute inset-0 size-full" title={t("room.aiLabel")} />
      <div className="absolute left-4 top-4 flex items-center gap-2">
        <span className="rounded-full bg-white/90 px-3 py-1 text-sm text-ink">{t("room.aiLabel")}</span>
        {label && (
          <span className="flex items-center gap-2 rounded-full bg-[#2f2628]/70 px-3 py-1 text-sm text-[#f4ecea] backdrop-blur">
            {state.activity === "listening" && <span className="size-1.5 animate-pulse rounded-full bg-rose" />}
            {label}
            {thinkingLong && <Dots />}
          </span>
        )}
      </div>

      {captions && state.caption && (
        <div className="absolute inset-x-0 bottom-0 flex justify-center px-8 pb-6">
          <p
            key={state.caption}
            lang={state.language ?? undefined}
            className="max-w-3xl rounded-[14px] bg-[#2f2628]/72 px-5 py-3 text-center font-serif text-[1.3rem] italic leading-snug text-[#fbf6f3] backdrop-blur animate-[caption-in_260ms_var(--ease-soft)]"
          >
            {state.caption}
          </p>
        </div>
      )}

      {(state.phase === "reconnecting" || state.phase === "connecting") && (
        <div className="absolute inset-0 grid place-items-center bg-[#2f2628]/45 backdrop-blur-[2px]">
          <div className="max-w-sm rounded-panel bg-surface px-6 py-5 text-center text-ink">
            <p className="font-medium">{state.phase === "reconnecting" ? t("room.reconnecting") : t("room.connecting")}</p>
            {state.phase === "reconnecting" && <p className="mt-1.5 text-sm text-ink-soft">{t("room.reconnectingHint")}</p>}
          </div>
        </div>
      )}
    </div>
  );
}

function Dots() {
  return (
    <span aria-hidden className="flex gap-0.5">
      {[0, 1, 2].map((i) => (
        <span key={i} className="size-1 animate-bounce rounded-full bg-current" style={{ animationDelay: `${i * 140}ms` }} />
      ))}
    </span>
  );
}

function SelfTile({ level, muted, camera }: { level: number; muted: boolean; camera: boolean }) {
  const { t } = useTranslation();
  const video = useRef<HTMLVideoElement>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);

  // Local preview only: the stream never leaves this element.
  useEffect(() => {
    if (!camera) return;
    let current: MediaStream | null = null;
    let cancelled = false;
    void navigator.mediaDevices
      .getUserMedia({ video: { width: 640, height: 360 }, audio: false })
      .then((s) => {
        if (cancelled) return s.getTracks().forEach((tr) => tr.stop());
        current = s;
        setStream(s);
      })
      .catch(() => setStream(null));
    return () => {
      cancelled = true;
      current?.getTracks().forEach((tr) => tr.stop());
      setStream(null);
    };
  }, [camera]);

  useEffect(() => {
    if (video.current) video.current.srcObject = stream;
  }, [stream]);

  const ring = muted ? 0 : Math.min(1, level * 9);
  return (
    <div className="absolute bottom-4 right-4 aspect-video w-60 overflow-hidden rounded-panel border border-white/10 bg-[#3d3335] shadow-[0_8px_30px_rgba(0,0,0,0.25)]">
      {camera && stream ? (
        <video ref={video} autoPlay muted playsInline className="size-full -scale-x-100 object-cover" />
      ) : (
        <div className="grid size-full place-items-center">
          <div className="relative grid size-16 place-items-center">
            <span
              aria-hidden
              className="absolute inset-0 rounded-full bg-rose/40 transition-transform duration-100"
              style={{ transform: `scale(${1 + ring * 0.45})` }}
            />
            <span className="relative grid size-16 place-items-center rounded-full bg-rose font-serif text-xl text-ink">{t("room.you").slice(0, 2)}</span>
          </div>
        </div>
      )}
      <span className="absolute bottom-2 left-2 flex items-center gap-1.5 rounded-full bg-[#2f2628]/70 px-2.5 py-0.5 text-sm">
        {muted && <MicOff className="size-3.5 text-clay" />}
        {t("room.you")}
      </span>
      {camera && <span className="absolute right-2 top-2 max-w-[11rem] rounded-[8px] bg-[#2f2628]/70 px-2 py-1 text-[0.7rem] leading-snug">{t("room.cameraNote")}</span>}
    </div>
  );
}

function ChatPanel({ turns, activity, disabled, onSend }: { turns: ChatTurn[]; activity: RoomState["activity"]; disabled: boolean; onSend: (text: string) => void }) {
  const { t } = useTranslation();
  const [text, setText] = useState("");
  const list = useRef<HTMLOListElement>(null);
  const lastText = turns.at(-1)?.text;
  const waiting = activity === "waiting";

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" });
  }, [turns.length, lastText]);

  function submit(e?: FormEvent) {
    e?.preventDefault();
    if (!text.trim() || disabled) return;
    onSend(text);
    setText("");
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <section className="flex min-h-0 flex-col overflow-hidden rounded-tile bg-bg text-ink">
      <ol ref={list} className="flex flex-1 flex-col gap-3 overflow-y-auto px-6 py-6">
        {turns.map((turn) => (
          <li key={turn.key} className={cn("flex", turn.speaker === "candidate" ? "justify-end" : "justify-start")}>
            <p
              className={cn(
                "max-w-[85%] whitespace-pre-wrap rounded-[18px] px-4 py-2.5 leading-relaxed",
                turn.speaker === "candidate" ? "rounded-br-[6px] bg-rose-soft" : "rounded-bl-[6px] bg-surface font-serif text-[1.05rem]",
                turn.pending && "opacity-60",
              )}
            >
              {turn.text}
              {turn.streaming && <span className="ml-0.5 inline-block h-4 w-1.5 translate-y-0.5 animate-pulse rounded-sm bg-ink-faint" />}
            </p>
          </li>
        ))}
      </ol>
      <form onSubmit={submit} className="border-t border-line bg-surface p-4">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value.slice(0, 4000))}
          onKeyDown={onKey}
          rows={3}
          disabled={disabled}
          autoFocus
          placeholder={t("room.textPlaceholder")}
          aria-label={t("room.textPlaceholder")}
          className={cn("w-full resize-none bg-transparent leading-relaxed placeholder:text-ink-faint focus:outline-none", waiting && "placeholder:text-rose-deep")}
        />
        <div className="flex items-center justify-between">
          <span className="text-sm text-ink-faint tabular">{t("room.chars", { count: text.length })}</span>
          <Button type="submit" variant="primary" disabled={disabled || !text.trim()}>
            {t("room.send")}
          </Button>
        </div>
      </form>
    </section>
  );
}

function TranscriptPanel({ turns, onClose }: { turns: ChatTurn[]; onClose: () => void }) {
  const { t } = useTranslation();
  const list = useRef<HTMLOListElement>(null);
  const count = turns.length;
  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [count]);
  const visible = useMemo(() => turns.filter((x) => x.text.trim()), [turns]);
  return (
    <aside className="hidden w-96 shrink-0 flex-col overflow-hidden rounded-tile bg-bg text-ink lg:flex">
      <div className="flex items-center justify-between border-b border-line px-5 py-4">
        <h2 className="font-serif text-lg">{t("room.controls.transcript")}</h2>
        <Button size="sm" variant="quiet" onClick={onClose}>
          {t("common.close")}
        </Button>
      </div>
      <ol ref={list} className="flex flex-1 flex-col gap-4 overflow-y-auto px-5 py-5">
        {visible.map((turn) => (
          <li key={turn.key}>
            <div className={cn("text-sm font-medium", turn.speaker === "candidate" ? "text-rose-deep" : "text-sky-deep")}>
              {turn.speaker === "candidate" ? t("room.you") : t("room.aiLabel")}
            </div>
            <p className={cn("mt-0.5 leading-relaxed", turn.speaker === "interviewer" && "font-serif")}>
              {turn.text}
              {turn.interrupted && " …"}
            </p>
          </li>
        ))}
      </ol>
    </aside>
  );
}
