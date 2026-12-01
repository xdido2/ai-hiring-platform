import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Link, NavLink, useNavigate, useParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus } from "lucide-react";
import { askAssistant, useConversations, useCreateConversation, useJobs, useMessages } from "@/api/staff";
import { qk } from "@/api/keys";
import type { Citation, Message } from "@/api/types";
import { ErrorPanel, LoadingRows } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/field";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatMs, formatRelative } from "@/lib/format";

/** FR-G-05: grounded answers across candidates, each claim with a source. */
export function AssistantPage() {
  const { t, i18n } = useTranslation();
  const { conversationId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const conversations = useConversations();
  const jobs = useJobs();
  const messages = useMessages(conversationId);
  const create = useCreateConversation();
  const [scope, setScope] = useState<string>("");
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const list = useRef<HTMLOListElement>(null);

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" });
  }, [messages.data?.length, pending]);

  async function ensureConversation(title: string) {
    if (conversationId) return conversationId;
    const c = await create.mutateAsync({ job_id: scope || null, title: title.slice(0, 120) });
    navigate(`/assistant/${c.id}`, { replace: true });
    return c.id;
  }

  async function ask(e?: FormEvent) {
    e?.preventDefault();
    const q = question.trim();
    if (!q || pending) return;
    setPending(q);
    setQuestion("");
    try {
      const id = await ensureConversation(q);
      await askAssistant(id, q, i18n.language);
      await qc.invalidateQueries({ queryKey: qk.messages(id) });
    } catch (err) {
      toast.error(errorText(t, err));
      setQuestion(q);
    } finally {
      setPending(null);
    }
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void ask();
    }
  }

  const jobTitle = (id: string | null) => jobs.data?.find((j) => j.id === id)?.title;

  return (
    <div className="grid min-h-[calc(100dvh-11rem)] gap-8 lg:grid-cols-[17rem_minmax(0,1fr)]">
      <aside className="flex flex-col gap-4">
        <Button variant="secondary" className="justify-start" onClick={() => navigate("/assistant")}>
          <Plus />
          {t("assistant.newChat")}
        </Button>
        {conversations.isPending ? (
          <LoadingRows rows={3} />
        ) : conversations.isError ? (
          <ErrorPanel error={conversations.error} />
        ) : conversations.data.length === 0 ? (
          <p className="px-3 text-sm text-ink-faint">{t("assistant.empty")}</p>
        ) : (
          <ul className="flex flex-col gap-0.5">
            {conversations.data.map((c) => (
              <li key={c.id}>
                <NavLink
                  to={`/assistant/${c.id}`}
                  className={({ isActive }) => cn("block rounded-field px-3 py-2.5 hover:bg-sunken", isActive && "bg-surface")}
                >
                  <span className="line-clamp-2 text-[0.95rem]">{c.title || t("assistant.untitled")}</span>
                  <span className="text-sm text-ink-faint">
                    {jobTitle(c.job_id) ?? t("assistant.scopeAll")}, {formatRelative(c.created_at)}
                  </span>
                </NavLink>
              </li>
            ))}
          </ul>
        )}
      </aside>

      <section className="flex min-h-0 flex-col">
        {!conversationId && (
          <div className="mb-6">
            <h1 className="font-serif text-[2rem] font-medium leading-tight tracking-tight">{t("assistant.title")}</h1>
            <p className="mt-2 max-w-2xl text-ink-soft">{t("assistant.lead")}</p>
            <label className="mt-5 flex max-w-sm flex-col gap-1.5 text-sm font-medium">
              {t("assistant.scope")}
              <Select value={scope} onChange={(e) => setScope(e.target.value)}>
                <option value="">{t("assistant.scopeAll")}</option>
                {(jobs.data ?? []).map((j) => (
                  <option key={j.id} value={j.id}>
                    {j.title}
                  </option>
                ))}
              </Select>
            </label>
          </div>
        )}

        <ol ref={list} className="flex flex-1 flex-col gap-5 overflow-y-auto pb-6">
          {(messages.data ?? []).map((m) => (
            <MessageItem key={m.id} m={m} />
          ))}
          {pending && (
            <>
              <li className="self-end rounded-[18px] rounded-br-[6px] bg-rose-soft px-4 py-2.5">{pending}</li>
              <li className="flex items-center gap-2 text-ink-soft">
                <Spinner className="size-3.5" />
                {t("common.loading")}
              </li>
            </>
          )}
        </ol>

        <form onSubmit={ask} className="sticky bottom-4 flex items-end gap-3 rounded-tile border border-line bg-surface p-3">
          <textarea
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={onKey}
            rows={2}
            maxLength={2000}
            placeholder={t("assistant.placeholder")}
            aria-label={t("assistant.placeholder")}
            className="min-h-12 flex-1 resize-none bg-transparent px-2 py-1.5 leading-relaxed placeholder:text-ink-faint focus:outline-none"
          />
          <Button type="submit" variant="primary" disabled={!question.trim() || !!pending}>
            {t("assistant.send")}
          </Button>
        </form>
      </section>
    </div>
  );
}

function MessageItem({ m }: { m: Message }) {
  const { t } = useTranslation();
  if (m.role === "user") {
    return <li className="max-w-[80%] self-end whitespace-pre-wrap rounded-[18px] rounded-br-[6px] bg-rose-soft px-4 py-2.5">{m.content}</li>;
  }
  const citations = m.citations ?? [];
  // Rows written before `grounding` existed fall back to "no citations = no source".
  const noSource = m.grounding ? m.grounding === "no_source" : citations.length === 0;
  return (
    <li className="flex max-w-[44rem] flex-col gap-3">
      {noSource && <span className="text-sm text-honey-deep">{t("assistant.noSource")}</span>}
      <p className={cn("whitespace-pre-wrap font-serif text-[1.08rem] leading-relaxed", noSource && "text-ink-soft")}>{m.content}</p>
      {citations.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-sm text-ink-soft">{t("assistant.sources")}</span>
          <ul className="flex flex-wrap gap-2">
            {citations.map((c, i) => (
              <li key={`${c.id}-${i}`}>
                <CitationLink c={c} />
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex items-center gap-3 text-sm text-ink-faint">
        {m.latency_ms !== null && <span className="tabular">{t("assistant.latency", { ms: m.latency_ms })}</span>}
      </div>
    </li>
  );
}

function citationTarget(c: Citation, t: TFunction): { label: string; href: string | null } {
  const who = c.candidate ?? "—";
  if (c.kind === "job_overview") {
    return { label: t("assistant.sourceJob", { title: c.job_title ?? "—" }), href: c.job_id ? `/jobs/${c.job_id}/candidates` : null };
  }
  const app = c.application_id ? `/applications/${c.application_id}` : null;
  if (c.kind === "candidate_record") return { label: t("assistant.sourceRecord", { who }), href: app };
  if (c.start_ms !== null && c.start_ms !== undefined) {
    return { label: t("assistant.sourceAt", { who, time: formatMs(c.start_ms) }), href: app && `${app}?t=${c.start_ms}` };
  }
  return { label: t("assistant.sourceCv", { who }), href: app };
}

function CitationLink({ c }: { c: Citation }) {
  const { t } = useTranslation();
  const { label, href } = citationTarget(c, t);
  if (!href) return <span className="rounded-full bg-sunken px-3 py-1 text-sm">{label}</span>;
  return (
    <Link to={href} className="inline-flex rounded-full bg-sky-soft px-3 py-1 text-sm text-sky-deep hover:bg-[#dbe8f0]">
      {label}
    </Link>
  );
}
