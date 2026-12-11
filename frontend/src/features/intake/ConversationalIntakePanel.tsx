/**
 * Voice / text intake: one question at a time.
 * * Asks only unanswered questions that fit the student (the server's plan reuses the
 *   profile form rules); a saved answer is never asked again.
 * * Answer by tapping an option (saved at once: the tap is the student's own choice), or by
 *   typing / speaking (en, mr, hi). Typed or spoken text is parsed into a value the student
 *   checks and confirms before anything is saved.
 * * "I don't know / later" skips a question and says which document will answer it; the
 *   skip is remembered on this device (profile questions only) so it is not asked again.
 * * Implausible answers ("13 years old" for a third-year degree) get a clarifying message
 *   and are never saved (the server checks again).
 * * Flags documents whose values still need the student's confirmation, and conflicts.
 * * No counters: just the current question.
 */
import { AlertTriangle, CheckCircle2, Mic, MicOff, Send, Sparkles, Volume2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

import {
  type Clarification,
  type IntakeQuestion,
  type ParsedCandidate,
  loadSkipped,
  saveSkipped,
  useConfirmIntake,
  useIntakePlan,
  useParseIntake,
} from "./api";
import { ClarificationNote } from "./ClarificationNote";
import { type SpeechLang, useSpeechInput } from "./useSpeechInput";
import { isDontKnowPhrase, placeholderForQuestion, validateFieldInput } from "./validate";

/** Turn the text of an option / edit box into the value type of the question. */
function coerce(q: Pick<IntakeQuestion, "field" | "type" | "unit"> | undefined, raw: string): unknown {
  const text = raw.trim();
  if (!q) return text;
  if (q.type === "integer") {
    const num = Number.parseInt(text.replace(/,/g, ""), 10);
    return text === "" || !Number.isFinite(num) ? null : num;
  }
  if (q.type === "number" || q.unit === "percent" || q.field.includes("percentage")) {
    const cleaned = text.replace(/%$/, "").replace(/,/g, "").trim();
    const num = Number(cleaned);
    return cleaned === "" || !Number.isFinite(num) ? null : num;
  }
  if (q.type === "boolean") return text === "true";
  return text;
}

export function ConversationalIntakePanel({ schemeId }: { schemeId?: string }) {
  const { t, i18n } = useTranslation();
  const initialLang = (i18n.resolvedLanguage?.slice(0, 2) as SpeechLang) || "en";
  const [lang, setLang] = useState<SpeechLang>(
    initialLang === "mr" || initialLang === "hi" ? initialLang : "en",
  );
  const [input, setInput] = useState("");
  // Profile questions: "I don't know" survives a reload. Scheme questions: this visit only.
  const [skippedFields, setSkippedFields] = useState<string[]>(() => (schemeId ? [] : loadSkipped()));
  const [clarifications, setClarifications] = useState<Clarification[]>([]);
  const [draftEdits, setDraftEdits] = useState<Record<string, string>>({});
  const [candidates, setCandidates] = useState<ParsedCandidate[]>([]);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [inputError, setInputError] = useState<string | null>(null);
  const [editErrors, setEditErrors] = useState<Record<string, string>>({});

  const plan = useIntakePlan(schemeId, skippedFields);
  const parse = useParseIntake();
  const confirm = useConfirmIntake(schemeId);
  // The hook gives the whole answer text (typed text kept + final speech), never a
  // fragment to append, so repeated speech events cannot duplicate words.
  const speech = useSpeechInput(setInput);

  const questions = (plan.data?.next_questions ?? []).filter(
    (q) => !skippedFields.includes(q.field),
  );
  const currentQ: IntakeQuestion | undefined = questions[0];

  useEffect(() => {
    setCandidates([]);
    setSkippedFields(schemeId ? [] : loadSkipped());
    setSavedNotice(null);
    setInput("");
    setInputError(null);
    setEditErrors({});
  }, [schemeId]);

  function updateSkipped(next: string[]) {
    setSkippedFields(next);
    if (!schemeId) saveSkipped(next);
  }

  function skip(field: string) {
    if (speech.listening) speech.stop();
    updateSkipped([...skippedFields.filter((f) => f !== field), field]);
    setCandidates([]);
    setClarifications([]);
    setInput("");
    setInputError(null);
    setEditErrors({});
    parse.reset();
  }

  useEffect(() => {
    const nextEdits: Record<string, string> = {};
    for (const c of candidates) {
      nextEdits[c.field] = c.value === null || c.value === undefined ? "" : String(c.value);
    }
    setDraftEdits(nextEdits);
  }, [candidates]);

  function handleParse(textOverride?: string) {
    const text = (textOverride ?? input).trim();
    if (!text) return;
    setSavedNotice(null);
    setInputError(null);
    setEditErrors({});

    if (currentQ && !isDontKnowPhrase(text)) {
      const hasIncomeWords =
        currentQ.field === "annual_family_income" &&
        /(lakh|lac|crore|thousand|\bk\b|month|लाख|हजार|करोड़|रुप)/i.test(text);
      const isDirectCheckable =
        currentQ.unit === "percent" ||
        currentQ.field.includes("percentage") ||
        ((currentQ.type === "integer" || currentQ.type === "number") && !hasIncomeWords) ||
        currentQ.type === "date";
      if (isDirectCheckable) {
        const err = validateFieldInput(currentQ.field, text, currentQ);
        if (err) {
          setInputError(err);
          setCandidates([]);
          return;
        }
      }
    }

    parse.mutate(
      {
        text,
        language: lang,
        target_field: currentQ?.field ?? null,
        scheme_id: schemeId ?? null,
      },
      {
        onSuccess: (res) => {
          if (res.dont_know && currentQ) {
            skip(currentQ.field);
            return;
          }
          setClarifications(res.clarifications ?? []);
          setCandidates(res.candidates);
          if (res.unmatched && res.candidates.length === 0) {
            setInputError(t("intake.unmatched"));
          }
        },
      },
    );
  }

  const questionOf = (field: string) => (plan.data?.next_questions ?? []).find((x) => x.field === field);

  function save(payload: Record<string, unknown>) {
    if (Object.keys(payload).length === 0) return;
    if (speech.listening) speech.stop();
    confirm.mutate({ answers: payload, skipped: skippedFields }, {
      onSuccess: () => {
        setCandidates([]);
        setClarifications([]);
        setInput("");
        parse.reset();
        setSavedNotice(t("intake.savedNotice"));
      },
    });
  }

  function handleConfirm() {
    const payload: Record<string, unknown> = {};
    const nextEditErrors: Record<string, string> = {};
    for (const c of candidates) {
      const raw = draftEdits[c.field] ?? "";
      const q = questionOf(c.field) ?? (c.field === currentQ?.field ? currentQ : undefined);
      if (raw !== "") {
        const err = validateFieldInput(c.field, raw, q);
        if (err) {
          nextEditErrors[c.field] = err;
        } else {
          payload[c.field] = coerce(q, raw);
        }
      }
    }
    if (Object.keys(nextEditErrors).length > 0) {
      setEditErrors(nextEditErrors);
      return;
    }
    setEditErrors({});
    save(payload);
  }

  /** Labels of a question's options: Yes / No, or the translated value. */
  const choicesOf = (q: Pick<IntakeQuestion, "field" | "type" | "values"> | undefined) => {
    if (!q) return null;
    if (q.type === "boolean") return ["true", "false"];
    return q.values && q.values.length > 0 ? q.values : null;
  };
  const choiceLabel = (field: string, type: string, v: string) =>
    type === "boolean" ? t(v === "true" ? "common.yes" : "common.no") : t(`values.${field}.${v}`, v);

  if (plan.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (plan.error || !plan.data) return <FormError error={plan.error} />;

  return (
    <Card className="space-y-4 border-primary/30" data-testid="conversational-intake-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <Sparkles aria-hidden="true" className="h-5 w-5 text-primary" />
            {t("intake.title")}
          </h2>
          <p className="text-xs text-muted-foreground">{t("intake.subtitle")}</p>
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label={t("intake.languageLabel")}
            className="min-h-9 rounded-md border border-border bg-background px-2 text-xs"
            value={lang}
            onChange={(e) => {
              if (speech.listening) speech.stop();
              setLang(e.target.value as SpeechLang);
            }}
          >
            <option value="en">English</option>
            <option value="mr">मराठी</option>
            <option value="hi">हिन्दी</option>
          </select>
        </div>
      </div>

      {plan.data.unconfirmed_documents.length > 0 && (
        <div className="rounded-md border border-warn/40 bg-warn-soft/50 p-3 text-xs" data-testid="intake-unconfirmed-docs">
          <p className="flex items-center gap-1.5 font-semibold text-warn">
            <AlertTriangle aria-hidden="true" className="h-4 w-4" />
            {t("intake.unconfirmedTitle", { count: plan.data.unconfirmed_documents.length })}
          </p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4">
            {plan.data.unconfirmed_documents.map((d) => (
              <li key={d.document_id}>
                <Link to={`/student#doc-${d.document_id}`} className="font-medium text-primary underline">
                  {t(`docTypes.${d.doc_type ?? ""}`, d.doc_type ?? d.filename ?? `Doc #${d.document_id}`)}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}

      {plan.data.conflicts.length > 0 && (
        <div className="rounded-md border border-fail/40 bg-fail-soft/40 p-3 text-xs" data-testid="intake-conflicts">
          <p className="font-semibold text-fail">{t("intake.conflictsTitle")}</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4">
            {plan.data.conflicts.map((c) => (
              <li key={`${c.field}-${c.code}`}>
                {c.field}: {typeof c.detail === "string" && c.detail ? c.detail : c.code}
              </li>
            ))}
          </ul>
        </div>
      )}

      {savedNotice && (
        <p role="status" className="flex items-center gap-1.5 rounded-md bg-ok-soft p-2.5 text-xs font-medium text-ok">
          <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
          {savedNotice}
        </p>
      )}

      {currentQ ? (
        <div className="space-y-3 rounded-lg border border-border bg-muted/30 p-3.5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="text-sm font-semibold flex items-center gap-1.5" data-testid="intake-current-question">
                <span>
                  {t(`fields.${currentQ.field}`, currentQ.field)}
                  {currentQ.unit === "INR" ? " (₹)" : currentQ.unit === "percent" ? " (%)" : ""}
                </span>
                {typeof window !== "undefined" && "speechSynthesis" in window && (
                  <button
                    type="button"
                    aria-label="Read question aloud"
                    title="Read question aloud"
                    onClick={() => {
                      try {
                        window.speechSynthesis.cancel();
                        const u = new SpeechSynthesisUtterance(t(`fields.${currentQ.field}`, currentQ.field));
                        u.lang = lang === "mr" ? "mr-IN" : lang === "hi" ? "hi-IN" : "en-IN";
                        window.speechSynthesis.speak(u);
                      } catch {
                        // speechSynthesis unavailable
                      }
                    }}
                    className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                  >
                    <Volume2 aria-hidden="true" className="h-3.5 w-3.5" />
                  </button>
                )}
              </p>
              {i18n.exists(`hints.${currentQ.field}`) && (
                <p className="mt-0.5 text-xs text-muted-foreground">{t(`hints.${currentQ.field}`)}</p>
              )}
              {(currentQ.needed_by_count ?? 0) > 0 && (
                <p className="mt-0.5 text-xs text-muted-foreground" data-testid="intake-needed-by">
                  {t("intake.neededBy", { count: currentQ.needed_by_count })}
                </p>
              )}
            </div>
            <Button
              type="button"
              variant="outline"
              className="min-h-8 px-2.5 text-xs"
              data-testid="intake-dont-know"
              onClick={() => skip(currentQ.field)}
            >
              {t("intake.dontKnow")}
            </Button>
          </div>

          {choicesOf(currentQ) && (
            <div className="flex flex-wrap gap-1.5" data-testid="intake-options">
              {choicesOf(currentQ)?.map((opt) => (
                <button
                  key={opt}
                  type="button"
                  disabled={confirm.isPending}
                  onClick={() => save({ [currentQ.field]: coerce(currentQ, opt) })}
                  className="min-h-9 rounded-full border border-border bg-background px-3 py-1 text-sm hover:border-primary"
                >
                  {choiceLabel(currentQ.field, currentQ.type, opt)}
                </button>
              ))}
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            <Input
              aria-label={t("intake.inputLabel")}
              aria-invalid={Boolean(inputError)}
              placeholder={placeholderForQuestion(currentQ)}
              className={`flex-1 min-w-[200px] ${inputError ? "border-fail focus-visible:ring-fail" : ""}`}
              value={input}
              readOnly={speech.listening}
              onChange={(e) => {
                setInput(e.target.value);
                if (inputError) setInputError(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  handleParse();
                }
              }}
            />
            {speech.supported && (
              <Button
                type="button"
                variant={speech.listening ? "danger" : "outline"}
                onClick={() => (speech.listening ? speech.stop() : speech.start(lang, input))}
                aria-label={speech.listening ? t("intake.stopVoice") : t("intake.startVoice")}
              >
                {speech.listening ? <MicOff aria-hidden="true" className="h-4 w-4" /> : <Mic aria-hidden="true" className="h-4 w-4" />}
              </Button>
            )}
            <Button type="button" onClick={() => handleParse()} disabled={parse.isPending || !input.trim()}>
              <Send aria-hidden="true" className="mr-1.5 h-4 w-4" />
              {t("intake.parseButton")}
            </Button>
          </div>
          {speech.listening && (
            <p role="status" className="text-xs text-primary" data-testid="intake-listening">
              {t("intake.listening")} <span className="italic text-muted-foreground">{speech.interim}</span>
            </p>
          )}
          {speech.error && <p className="text-xs text-fail">{t("intake.voiceError")}</p>}
          {inputError && (
            <p role="alert" className="text-xs font-medium text-fail" data-testid="intake-field-error">
              {inputError}
            </p>
          )}
          {!inputError && parse.data?.unmatched && (
            <p role="alert" className="text-xs font-medium text-fail">
              {t("intake.unmatched")}
            </p>
          )}
        </div>
      ) : (
        <p className="flex items-center gap-2 rounded-md bg-ok-soft/60 p-3 text-sm font-medium text-ok" data-testid="intake-all-complete">
          <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
          {t("intake.allAnswered")}
        </p>
      )}

      {clarifications.length > 0 && <ClarificationNote items={clarifications} />}

      {(plan.data.skipped ?? []).length > 0 && (
        <div className="rounded-md border border-border bg-muted/30 p-3 text-xs" data-testid="intake-later">
          <p className="font-semibold">{t("intake.laterTitle")}</p>
          <ul className="mt-1 space-y-1">
            {(plan.data.skipped ?? []).map((q) => (
              <li key={q.field} className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  {t(`fields.${q.field}`, q.field)}
                  {" · "}
                  {(q.from_documents ?? []).length > 0
                    ? t("intake.laterFromDoc", {
                        doc: (q.from_documents ?? []).map((d) => t(`docTypes.${d}`, d)).join(" / "),
                      })
                    : t("intake.laterAskAgain")}
                </span>
                <button
                  type="button"
                  className="text-primary underline"
                  onClick={() => updateSkipped(skippedFields.filter((f) => f !== q.field))}
                >
                  {t("intake.answerNow")}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {candidates.length > 0 && (
        <div className="space-y-3 rounded-lg border border-primary/40 bg-primary-soft/30 p-3.5" data-testid="intake-candidates">
          <p className="text-sm font-semibold">{t("intake.reviewTitle")}</p>
          {candidates.map((c) => {
            const q = questionOf(c.field) ?? (c.field === currentQ?.field ? currentQ : undefined);
            const choices = choicesOf(q);
            return (
            <div key={c.field} className="space-y-1 rounded-md border border-border bg-background p-2.5">
              <label htmlFor={`intake-edit-${c.field}`} className="text-xs font-medium">
                {t(`fields.${c.field}`, c.field)}
              </label>
              {choices && q ? (
                <select
                  id={`intake-edit-${c.field}`}
                  className="block min-h-10 w-full rounded-md border border-border bg-background px-2 text-sm"
                  value={draftEdits[c.field] ?? ""}
                  onChange={(e) => setDraftEdits((prev) => ({ ...prev, [c.field]: e.target.value }))}
                >
                  <option value="">{t("questions.notAnswered")}</option>
                  {choices.map((v) => (
                    <option key={v} value={v}>
                      {choiceLabel(c.field, q.type, v)}
                    </option>
                  ))}
                </select>
              ) : (
                <Input
                  id={`intake-edit-${c.field}`}
                  value={draftEdits[c.field] ?? ""}
                  onChange={(e) => setDraftEdits((prev) => ({ ...prev, [c.field]: e.target.value }))}
                />
              )}
              {editErrors[c.field] && (
                <p role="alert" className="text-xs font-medium text-fail">
                  {editErrors[c.field]}
                </p>
              )}
              {!c.valid && c.error_code && (
                <p className="text-xs text-fail">
                  {t(`profile.errors.${c.error_code}`, { defaultValue: c.error_code, ...(c.error_params ?? {}) })}
                </p>
              )}
              {c.conflicts_with_document && (
                <p className="text-xs text-warn">
                  {t("intake.docConflict", {
                    doc: t(`docTypes.${c.conflicts_with_document.document_type ?? ""}`, c.conflicts_with_document.document_type ?? ""),
                    val: String(c.conflicts_with_document.document_value),
                  })}
                </p>
              )}
            </div>
            );
          })}
          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={handleConfirm} disabled={confirm.isPending || clarifications.length > 0}>
              {t("intake.confirmSave")}
            </Button>
            <Button type="button" variant="outline" onClick={() => setCandidates([])}>
              {t("common.cancel")}
            </Button>
          </div>
          <FormError error={confirm.error} />
        </div>
      )}
    </Card>
  );
}
