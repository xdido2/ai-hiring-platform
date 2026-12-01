import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export type Tone = "neutral" | "rose" | "olive" | "sky" | "honey" | "clay" | "outline";

const tones: Record<Tone, string> = {
  neutral: "bg-sunken text-ink-soft",
  rose: "bg-rose-soft text-rose-deep",
  olive: "bg-olive-soft text-olive-deep",
  sky: "bg-sky-soft text-sky-deep",
  honey: "bg-honey-soft text-honey-deep",
  clay: "bg-clay-soft text-clay-deep",
  outline: "border border-dashed border-line-strong text-ink-soft",
};

export function Pill({ tone = "neutral", children, className, dot }: { tone?: Tone; children: ReactNode; className?: string; dot?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-sm", tones[tone], className)}>
      {dot && <span aria-hidden className="size-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}
