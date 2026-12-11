/**
 * Journey v2, Steps 1 to 3: "Tell us about yourself", the student's front door.
 *
 *   1. Talk or type several things at once -> chips to check -> confirm (TellUsPanel).
 *   2. Then one missing question at a time, with "I don't know / later"
 *      (ConversationalIntakePanel; the most useful question first).
 *   3. The results in plain words, top three first (PlainSummaryCard).
 * "Ask a question" switches to the assistant in the same place (question mode).
 * "I would rather fill a form" opens the existing profile form: both end in the same
 * saved answers.
 */
import { MessageCircleQuestion, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { PageHeader } from "@/components/PageHeader";
import { StudentNav } from "@/components/StudentNav";
import { cn } from "@/lib/utils";
import { AskPanel } from "@/features/assistant/AskPanel";
import { ConversationalIntakePanel } from "@/features/intake/ConversationalIntakePanel";
import { PlainSummaryCard } from "@/features/intake/PlainSummaryCard";
import { TellUsPanel } from "@/features/intake/TellUsPanel";
import { YourDetailsCard } from "@/features/intake/YourDetailsCard";
import type { SpeechLang } from "@/features/intake/useSpeechInput";

/** Set once the student has seen this page, so the documents page stops sending them here. */
export const ABOUT_SEEN = "about.seen";

export function AboutYouPage() {
  const { t, i18n } = useTranslation();
  const [params, setParams] = useSearchParams();
  const mode = params.get("mode") === "ask" ? "ask" : "tell";
  const start = (i18n.resolvedLanguage ?? "en").slice(0, 2);
  const [lang, setLang] = useState<SpeechLang>(start === "mr" || start === "hi" ? start : "en");

  useEffect(() => {
    try {
      window.sessionStorage.setItem(ABOUT_SEEN, "1");
    } catch {
      // storage unavailable: the redirect simply happens again
    }
  }, []);

  const tab = (value: "tell" | "ask", label: string, Icon: typeof UserRound) => (
    <button
      type="button"
      role="tab"
      aria-selected={mode === value}
      data-testid={`about-mode-${value}`}
      onClick={() => setParams(value === "ask" ? { mode: "ask" } : {}, { replace: true })}
      className={cn(
        "flex min-h-11 items-center gap-2 rounded-lg border px-4 py-2 text-sm font-semibold",
        mode === value ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card hover:border-primary/50",
      )}
    >
      <Icon aria-hidden="true" className="h-4 w-4" />
      {label}
    </button>
  );

  return (
    <div className="space-y-6">
      <PageHeader eyebrow={t("about.eyebrow")} title={t("about.title")} description={t("about.intro")} />
      <StudentNav />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="tablist" aria-label={t("about.modeLabel")} className="flex flex-wrap gap-2">
          {tab("tell", t("about.modeTell"), UserRound)}
          {tab("ask", t("about.modeAsk"), MessageCircleQuestion)}
        </div>
        {mode === "tell" && (
          <div className="flex items-center gap-3">
            <select
              aria-label={t("intake.languageLabel")}
              className="min-h-9 rounded-md border border-border bg-background px-2 text-sm"
              value={lang}
              onChange={(e) => setLang(e.target.value as SpeechLang)}
            >
              <option value="en">English</option>
              <option value="mr">मराठी</option>
              <option value="hi">हिन्दी</option>
            </select>
            <Link to="/student/profile" className="text-sm font-medium text-primary underline" data-testid="about-form-link">
              {t("about.formLink")}
            </Link>
          </div>
        )}
      </div>

      {mode === "ask" ? (
        <AskPanel />
      ) : (
        <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
          <div className="space-y-6">
            <TellUsPanel lang={lang} />
            <ConversationalIntakePanel />
          </div>
          <div className="space-y-6">
            <PlainSummaryCard />
            <YourDetailsCard />
          </div>
        </div>
      )}
    </div>
  );
}
