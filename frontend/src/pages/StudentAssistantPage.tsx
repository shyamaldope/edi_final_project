/**
 * Student area, step 3 (SPEC F11): chat with the assistant.
 *
 * Every answer shows which tools ran and its sources: GR passages and rules open
 * the GR page with the quote highlighted. Refusals (off-topic, injection, another
 * person's data) are labelled. The disclaimer is shown under every answer.
 */
import { Send } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { StudentNav } from "@/components/StudentNav";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/PageHeader";
import { Card } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import {
  type ChatReply,
  type Citation,
  useChat,
} from "@/features/assistant/api";
import { ConversationalIntakePanel } from "@/features/intake/ConversationalIntakePanel";
import { SourcePageDialog } from "@/features/results/SourcePage";

interface Turn {
  question: string;
  reply: ChatReply;
}

const EXAMPLES = [
  "assistant.examples.why",
  "assistant.examples.income",
  "assistant.examples.whatIf",
  "assistant.examples.search",
];

function AssistantIntakeToggle() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-primary/30 bg-primary-soft/40 p-4">
        {!open ? (
          <div>
            <h2 className="text-base font-semibold">{t("intake.title")}</h2>
            <p className="text-xs text-muted-foreground">{t("intake.subtitle")}</p>
          </div>
        ) : (
          <span />
        )}
        <Button type="button" variant={open ? "outline" : "default"} onClick={() => setOpen((v) => !v)} data-testid="toggle-intake-btn">
          {open ? t("intake.hideButton") : t("intake.openButton")}
        </Button>
      </div>
      {open && <ConversationalIntakePanel />}
    </div>
  );
}

function SourceItem({
  source,
  onOpen,
}: {
  source: Citation;
  onOpen: (s: Citation) => void;
}) {
  const { t } = useTranslation();
  const canOpen =
    source.doc_id !== null &&
    source.page !== null &&
    (source.kind === "gr" || source.kind === "rule");
  return (
    <li className="text-sm">
      <span className="font-medium">
        {t(`assistant.kinds.${source.kind}`)}:
      </span>{" "}
      {canOpen ? (
        <button
          type="button"
          className="underline underline-offset-2 hover:text-primary"
          onClick={() => onOpen(source)}
        >
          {t("assistant.grPage", { doc: source.doc_id, page: source.page })}
        </button>
      ) : (
        <span>
          {source.label}
          {source.status && ` (${t(`results.status.${source.status}`)})`}
        </span>
      )}
      {source.quote && source.kind === "rule" && (
        <span className="block italic text-muted-foreground">
          “{source.quote}”
        </span>
      )}
    </li>
  );
}

function Answer({
  turn,
  onOpen,
}: {
  turn: Turn;
  onOpen: (s: Citation) => void;
}) {
  const { t } = useTranslation();
  const { reply } = turn;
  const refused =
    reply.guardrail && !["unknown_citations_removed"].includes(reply.guardrail);
  return (
    <Card className="space-y-3" data-testid="answer">
      <p className="rounded-md bg-muted px-3 py-2 font-medium">
        {turn.question}
      </p>
      {refused && (
        <p className="text-sm font-medium text-warn" data-testid="guardrail">
          {t(`assistant.guardrails.${reply.guardrail}`, {
            defaultValue: t("assistant.guardrails.other"),
          })}
        </p>
      )}
      <p className="whitespace-pre-line" lang={reply.lang}>
        {reply.answer}
      </p>
      {reply.tool_calls.length > 0 && (
        <p className="text-sm text-muted-foreground">
          {t("assistant.toolsUsed")}:{" "}
          {reply.tool_calls
            .map((c) =>
              t(`assistant.tools.${c.tool}`, { defaultValue: c.tool }),
            )
            .join(", ")}
        </p>
      )}
      {reply.sources.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold">{t("assistant.sources")}</h3>
          <ul className="mt-1 space-y-1">
            {reply.sources.map((s) => (
              <SourceItem key={s.id} source={s} onOpen={onOpen} />
            ))}
          </ul>
        </div>
      )}
      <p role="note" className="text-xs text-muted-foreground">
        {t("disclaimer")}
      </p>
    </Card>
  );
}

export function StudentAssistantPage() {
  const { t } = useTranslation();
  const chat = useChat();
  const [message, setMessage] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [open, setOpen] = useState<Citation | null>(null);

  const ask = (question: string) => {
    const text = question.trim();
    if (!text || chat.isPending) return;
    chat.mutate(text, {
      onSuccess: (reply) => {
        setTurns((old) => [{ question: text, reply }, ...old]); // newest first
        setMessage("");
      },
    });
  };
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    ask(message);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={t("assistant.eyebrow")}
        title={t("assistant.pageTitle")}
        description={t("assistant.pageIntro")}
      />
      <StudentNav />
      <AssistantIntakeToggle />
      <Card className="space-y-3">
        <h2 className="text-xl font-semibold">{t("assistant.title")}</h2>
        <p className="text-muted-foreground">{t("assistant.intro")}</p>
        <form onSubmit={onSubmit} className="space-y-2">
          <Label htmlFor="assistant-message">{t("assistant.label")}</Label>
          <div className="flex gap-2">
            <Input
              id="assistant-message"
              value={message}
              maxLength={1000}
              onChange={(e) => setMessage(e.target.value)}
              placeholder={t("assistant.placeholder")}
            />
            <Button type="submit" disabled={chat.isPending || !message.trim()}>
              <Send aria-hidden="true" className="h-4 w-4" />
              {chat.isPending ? t("assistant.thinking") : t("assistant.send")}
            </Button>
          </div>
        </form>
        <div
          className="flex flex-wrap gap-2"
          aria-label={t("assistant.examplesLabel")}
        >
          {EXAMPLES.map((key) => (
            <Button
              key={key}
              type="button"
              variant="outline"
              className="text-sm"
              onClick={() => ask(t(key))}
              disabled={chat.isPending}
            >
              {t(key)}
            </Button>
          ))}
        </div>
        <FormError error={chat.error} />
      </Card>
      <section
        aria-live="polite"
        aria-label={t("assistant.conversation")}
        className="space-y-4"
      >
        {turns.map((turn, i) => (
          <Answer key={turns.length - i} turn={turn} onOpen={setOpen} />
        ))}
      </section>
      {open && open.doc_id && open.page !== null && (
        <SourcePageDialog
          docId={open.doc_id}
          page={open.page}
          quote={open.quote ?? ""}
          onClose={() => setOpen(null)}
        />
      )}
    </div>
  );
}
