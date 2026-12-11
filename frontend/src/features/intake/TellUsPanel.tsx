/**
 * Journey v2, Step 1: "Tell us about yourself" (the front door).
 *
 * The student types or speaks several things at once ("I am a girl, third year BTech,
 * my father is a farmer"). The server turns it into CANDIDATE chips; nothing is saved
 * until the student checks, edits or removes the chips and presses Confirm.
 * * Shows which mode understood the text: on our server (offline parser) or Google
 *   Gemini (only when the student allowed it and every data-use check passed).
 * * Things no scheme rule uses ("farmer") are shown as "noted, not used", never saved.
 * * Implausible input gets a clarifying question and saves nothing.
 */
import { CheckCircle2, Mic, MicOff, Send, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

import { type ParseResponse, type ParsedCandidate, useConfirmIntake, useIntakePlan, useParseIntake } from "./api";
import { ClarificationNote } from "./ClarificationNote";
import { type SpeechLang, useSpeechInput } from "./useSpeechInput";
import { validateFieldInput } from "./validate";

/** The chip's text for a value: Yes / No, a translated choice, or rupees. */
function useShowValue() {
  const { t } = useTranslation();
  return (c: ParsedCandidate) => {
    if (typeof c.value === "boolean") return t(c.value ? "common.yes" : "common.no");
    if (c.field === "annual_family_income" && typeof c.value === "number") {
      return `₹${c.value.toLocaleString("en-IN")}`;
    }
    const text = String(c.value);
    return t(`values.${c.field}.${text}`, text);
  };
}

/** An edited chip keeps the type of the value it replaces. */
function coerceLike(original: unknown, raw: string, field?: string): unknown {
  const text = raw.trim();
  if (typeof original === "number" || field?.includes("percentage")) {
    const cleaned = text.replace(/%$/, "").replace(/,/g, "").trim();
    const num = Number(cleaned);
    return Number.isFinite(num) ? num : null;
  }
  if (typeof original === "boolean") return ["true", "yes", "हो", "होय", "हाँ", "हां"].includes(text.toLowerCase());
  return text;
}

export function TellUsPanel({ lang }: { lang: SpeechLang }) {
  const { t } = useTranslation();
  const showValue = useShowValue();
  const [text, setText] = useState("");
  const [result, setResult] = useState<ParseResponse | null>(null);
  const [removed, setRemoved] = useState<string[]>([]);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [editing, setEditing] = useState<string | null>(null);
  const [saved, setSaved] = useState<string[] | null>(null);
  const [chipErrors, setChipErrors] = useState<Record<string, string>>({});
  const parse = useParseIntake();
  const confirm = useConfirmIntake();
  const plan = useIntakePlan();
  const speech = useSpeechInput(setText);

  function understand() {
    const said = text.trim();
    if (!said) return;
    if (speech.listening) speech.stop();
    setSaved(null);
    parse.mutate(
      { text: said, language: lang },
      {
        onSuccess: (res) => {
          setResult(res);
          setRemoved([]);
          setEdits({});
          setChipErrors({});
          setEditing(null);
        },
      },
    );
  }

  const chips = (result?.candidates ?? []).filter((c) => !removed.includes(c.field));
  const blocked = (result?.clarifications ?? []).length > 0;
  const usable = chips.filter((c) => c.valid || edits[c.field] !== undefined);

  function save() {
    const answers: Record<string, unknown> = {};
    const nextErrors: Record<string, string> = {};
    for (const c of usable) {
      const edited = edits[c.field];
      if (edited !== undefined) {
        const inferredType =
          typeof c.value === "number"
            ? "number"
            : typeof c.value === "boolean"
              ? "boolean"
              : c.field.includes("percentage")
                ? "number"
                : "string";
        const err = validateFieldInput(c.field, edited, {
          type: inferredType,
          unit: c.field.includes("percentage") ? "percent" : null,
          min: c.field.includes("percentage") ? 0 : c.field === "annual_family_income" ? 0 : null,
          max: c.field.includes("percentage") ? 100 : null,
          values: null,
        });
        if (err) {
          nextErrors[c.field] = err;
          continue;
        }
        answers[c.field] = coerceLike(c.value, edited, c.field);
      } else {
        answers[c.field] = c.value;
      }
    }
    if (Object.keys(nextErrors).length > 0) {
      setChipErrors(nextErrors);
      return;
    }
    setChipErrors({});
    if (Object.keys(answers).length === 0) return;
    confirm.mutate(
      { answers, stated_age: result?.stated_age ?? null },
      {
        onSuccess: (data) => {
          setSaved(data.saved_fields);
          setResult(null);
          setText("");
        },
      },
    );
  }

  return (
    <Card className="space-y-3" data-testid="tell-us-panel">
      <label htmlFor="tell-us-text" className="block text-sm font-semibold">
        {t("about.tellUsLabel")}
      </label>
      <p className="text-xs text-muted-foreground">{t("about.tellUsExample")}</p>
      <textarea
        id="tell-us-text"
        className="block min-h-24 w-full rounded-md border border-border bg-background p-2.5 text-sm"
        value={text}
        readOnly={speech.listening}
        onChange={(e) => setText(e.target.value)}
        placeholder={t("about.tellUsPlaceholder")}
      />
      <div className="flex flex-wrap gap-2">
        {speech.supported && (
          <Button
            type="button"
            variant={speech.listening ? "danger" : "outline"}
            onClick={() => (speech.listening ? speech.stop() : speech.start(lang, text))}
            aria-label={speech.listening ? t("intake.stopVoice") : t("intake.startVoice")}
          >
            {speech.listening ? <MicOff aria-hidden="true" className="h-4 w-4" /> : <Mic aria-hidden="true" className="h-4 w-4" />}
            <span className="ml-1.5">{speech.listening ? t("intake.stopVoice") : t("about.speak")}</span>
          </Button>
        )}
        <Button type="button" onClick={understand} disabled={parse.isPending || !text.trim()} data-testid="tell-us-understand">
          <Send aria-hidden="true" className="mr-1.5 h-4 w-4" />
          {t("about.understand")}
        </Button>
      </div>
      {speech.listening && (
        <p role="status" className="text-xs text-primary">
          {t("intake.listening")} <span className="italic text-muted-foreground">{speech.interim}</span>
        </p>
      )}
      {speech.error && <p className="text-xs text-fail">{t("intake.voiceError")}</p>}
      <p className="text-xs text-muted-foreground">{t("about.voiceNote")}</p>
      <FormError error={parse.error} />

      {saved && (
        <p role="status" className="flex items-center gap-1.5 rounded-md bg-ok-soft p-2.5 text-xs font-medium text-ok" data-testid="tell-us-saved">
          <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
          <span>
            {t("about.savedCount", { count: saved.length })}{" "}
            {(plan.data?.next_questions?.length ?? 0) > 0
              ? "Please answer the missing question below to see all eligible schemes."
              : "All needed details saved — check Your schemes so far on the right."}
          </span>
        </p>
      )}

      {result && (
        <div className="space-y-3 rounded-lg border border-primary/40 bg-primary-soft/30 p-3.5" data-testid="tell-us-chips">
          <p className="text-xs text-muted-foreground" data-testid="tell-us-mode">
            {t(result.mode === "gemini" ? "about.modeGemini" : "about.modeLocal")}
          </p>
          {result.clarifications && <ClarificationNote items={result.clarifications} />}
          {chips.length === 0 && !blocked && <p className="text-sm text-warn">{t("about.nothingUnderstood")}</p>}
          {chips.length > 0 && (
            <>
              <p className="text-sm font-semibold">{t("about.checkChips")}</p>
              <ul className="flex flex-wrap gap-2">
                {chips.map((c) => (
                  <li
                    key={c.field}
                    data-testid={`chip-${c.field}`}
                    className={
                      "flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm " +
                      (c.valid ? "border-primary/50 bg-background" : "border-fail/50 bg-fail-soft/40")
                    }
                  >
                    <span className="text-muted-foreground">{t(`fields.${c.field}`, c.field)}:</span>
                    {editing === c.field ? (
                      <input
                        aria-label={t(`fields.${c.field}`, c.field)}
                        className="w-28 rounded border border-border bg-background px-1 text-sm"
                        autoFocus
                        value={edits[c.field] ?? String(c.value)}
                        onChange={(e) => setEdits((prev) => ({ ...prev, [c.field]: e.target.value }))}
                        onBlur={() => setEditing(null)}
                      />
                    ) : (
                      <button
                        type="button"
                        className="font-medium underline decoration-dotted"
                        title={t("about.editChip")}
                        onClick={() => setEditing(c.field)}
                      >
                        {edits[c.field] ?? showValue(c)}
                      </button>
                    )}
                    {c.note && <span className="text-xs text-muted-foreground">({t(`about.notes.${c.note}`, c.note)})</span>}
                    <button
                      type="button"
                      aria-label={t("about.removeChip", { field: t(`fields.${c.field}`, c.field) })}
                      onClick={() => setRemoved((prev) => [...prev, c.field])}
                      className="rounded-full p-0.5 hover:bg-muted"
                    >
                      <X aria-hidden="true" className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
              {Object.keys(chipErrors).length > 0 && (
                <ul role="alert" className="space-y-0.5 text-xs font-medium text-fail" data-testid="tell-us-chip-errors">
                  {Object.entries(chipErrors).map(([f, msg]) => (
                    <li key={f}>
                      {t(`fields.${f}`, f)}: {msg}
                    </li>
                  ))}
                </ul>
              )}
              {chips.some((c) => !c.valid && c.error_code && c.error_code !== "needs_clarification") && (
                <ul className="space-y-0.5 text-xs text-fail">
                  {chips
                    .filter((c) => !c.valid && c.error_code && c.error_code !== "needs_clarification")
                    .map((c) => (
                      <li key={c.field}>
                        {t(`fields.${c.field}`, c.field)}:{" "}
                        {t(`profile.errors.${c.error_code ?? ""}`, { defaultValue: c.error_code ?? "", ...(c.error_params ?? {}) })}
                      </li>
                    ))}
                </ul>
              )}
            </>
          )}
          {(result.notes ?? []).length > 0 && (
            <p className="text-xs text-muted-foreground" data-testid="tell-us-notes">
              {t("about.notedNotUsed", { words: (result.notes ?? []).map((n) => t(`about.noteWords.${n}`, n)).join(", ") })}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={save} disabled={confirm.isPending || blocked || usable.length === 0} data-testid="tell-us-confirm">
              {t("intake.confirmSave")}
            </Button>
            <Button type="button" variant="outline" onClick={() => setResult(null)}>
              {t("common.cancel")}
            </Button>
          </div>
          <FormError error={confirm.error} />
        </div>
      )}
    </Card>
  );
}
