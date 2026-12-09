/**
 * Guided profile (onboarding): one short section at a time.
 *
 * * Personalised: the server sends only the questions that fit the student's education
 *   level and the schemes relevant to them (a Class 6 student never sees semester, CGPA or
 *   engineering questions; a direct diploma student is never asked about 12th) and narrows
 *   the choices (junior college: arts / commerce / science streams, 11th / 12th).
 * * Simple: no "N of M answered" counters; a section shows a tick once it is complete.
 *   After a save the page stays on the section only if new questions appeared in it.
 * * Guidance: confusing questions have a short hint (what to enter, where to find it).
 * * Validation: checked here first (range, required, CGPA <= scale, semester vs year) and
 *   again by the server, whose messages are shown next to the field.
 * * Nothing typed is lost: answers in other sections stay as drafts until saved, and the
 *   browser warns before leaving with unsaved answers.
 * Values from confirmed documents are locked; typed answers are low-trust.
 */
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileText, Info, Lock } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { StudentNav } from "@/components/StudentNav";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { type FormField, PROFILE_FORM_KEY, type ProfileForm, useProfileForm } from "@/features/applications/api";
import { GradeScaleHelper } from "@/features/profile/GradeScaleHelper";
import { type AnswerError, checkSection, serverErrors } from "@/features/profile/validate";
import { useSaveAnswers } from "@/features/results/api";
import { cn } from "@/lib/utils";

function toValue(f: FormField, raw: string): unknown {
  if (raw === "") return null;
  if (f.type === "integer") return Number.parseInt(raw, 10);
  if (f.type === "number") return Number(raw);
  if (f.type === "boolean") return raw === "true";
  return raw;
}

function display(value: unknown): string {
  return value === null || value === undefined ? "" : String(value);
}

export function ProfilePage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const form = useProfileForm();
  const save = useSaveAnswers();
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [dirty, setDirty] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<AnswerError[]>([]);
  const [newQuestions, setNewQuestions] = useState(false);

  const sections = form.data?.sections ?? [];
  const section = sections[Math.min(step, Math.max(sections.length - 1, 0))];
  const allFields = sections.flatMap((s) => s.fields);
  const level = allFields.find((f) => f.field === "course_level")?.value;

  // Saved values fill every field the student has not changed yet.
  useEffect(() => {
    if (!form.data) return;
    setDraft((prev) => {
      const next = { ...prev };
      for (const s of form.data.sections)
        for (const f of s.fields) if (!dirty.has(f.field)) next[f.field] = display(f.value);
      return next;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when the server data changes
  }, [form.data]);

  // Warn before closing the tab with unsaved answers.
  useEffect(() => {
    if (dirty.size === 0) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  if (form.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (!form.data || !section) return <FormError error={form.error} />;
  const last = step >= sections.length - 1;
  // A follow-up question (disability %, 12th %) hides at once when the answer it depends
  // on changes in the draft, so it is neither shown, checked nor sent.
  const answerOf = (name: string) => draft[name] ?? display(allFields.find((f) => f.field === name)?.value);
  const isShown = (f: FormField) => !f.depends_on || (f.depends_values ?? []).includes(answerOf(f.depends_on));
  const current = { ...section, fields: section.fields.filter(isShown) };

  function change(field: string, value: string) {
    setDraft({ ...draft, [field]: value });
    setDirty(new Set(dirty).add(field));
    setErrors(errors.filter((e) => e.field !== field));
  }

  async function saveSection() {
    setNewQuestions(false);
    const local = checkSection(current.fields, draft, allFields);
    setErrors(local);
    if (local.length > 0) return;
    const body: Record<string, unknown> = {};
    for (const f of current.fields) if (!f.locked) body[f.field] = toValue(f, draft[f.field] ?? "");
    try {
      if (Object.keys(body).length > 0) await save.mutateAsync({ answers: body, section: current.key });
    } catch (error) {
      const fromServer = serverErrors(error);
      if (fromServer.length > 0) {
        setErrors(fromServer);
        save.reset();
      }
      return;
    }
    const saved = new Set(dirty);
    for (const f of current.fields) saved.delete(f.field);
    setDirty(saved);
    // Some answers change which questions are asked (education level, "yes" to a gate
    // question). Stay on this section only if new unanswered questions appeared in it.
    const before = new Set(current.fields.map((f) => f.field));
    await queryClient.invalidateQueries({ queryKey: PROFILE_FORM_KEY });
    const fresh = queryClient.getQueryData<ProfileForm>(PROFILE_FORM_KEY)?.sections ?? sections;
    const here = fresh.findIndex((s) => s.key === current.key);
    const appeared = (fresh[here]?.fields ?? []).some((f) => !before.has(f.field) && !f.locked && f.value == null);
    if (appeared) {
      setStep(here);
      setNewQuestions(true);
    } else if (here === -1 ? step >= fresh.length : here >= fresh.length - 1) navigate("/student");
    else setStep(here === -1 ? step : here + 1);
  }

  const errorText = (e: AnswerError) =>
    t(`profile.errors.${e.code}`, {
      ...e.params,
      allowed: Array.isArray(e.params.allowed) ? e.params.allowed.join(", ") : e.params.allowed,
    });
  const optionLabel = (f: FormField, v: string) => {
    if (f.type === "boolean") return t(v === "true" ? "common.yes" : "common.no");
    if (f.field === "course_year" && level === "hsc") return t(`values.course_year_hsc.${v}`, v);
    if (f.field === "school_class") return t("values.school_class", { n: v });
    return t(`values.${f.field}.${v}`, v);
  };

  return (
    <div className="space-y-6">
      <PageHeader eyebrow={t("profile.eyebrow")} title={t("profile.title")} description={t("profile.intro")} />
      <StudentNav />
      {form.data.update_year_reminder && (
        <p role="status" className="flex items-start gap-2 rounded-md border border-warn/40 bg-warn-soft p-3 text-sm text-warn">
          <AlertTriangle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
          {t("profile.yearReminder")}
        </p>
      )}
      <Card className="space-y-3 p-4">
        <div
          role="progressbar"
          aria-valuenow={form.data.percent}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={t("profile.title")}
          className="h-2 overflow-hidden rounded-full bg-muted"
        >
          <div className="h-full bg-primary transition-all" style={{ width: `${form.data.percent}%` }} />
        </div>
        {form.data.percent === 100 && (
          <p className="flex items-center gap-2 text-sm text-ok">
            <CheckCircle2 aria-hidden="true" className="h-4 w-4" /> {t("profile.complete")}
          </p>
        )}
        <nav aria-label={t("profile.title")} className="flex flex-wrap gap-2">
          {sections.map((s, i) => {
            const unsaved = s.fields.some((f) => dirty.has(f.field));
            const complete = s.fields.every((f) => f.value !== null && f.value !== undefined);
            return (
              <button
                key={s.key}
                type="button"
                onClick={() => {
                  setStep(i);
                  setErrors([]);
                  setNewQuestions(false);
                }}
                aria-current={i === step ? "step" : undefined}
                className={cn(
                  "min-h-11 rounded-full border px-3 text-sm",
                  i === step ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card hover:bg-muted",
                )}
              >
                {complete && <CheckCircle2 aria-hidden="true" className="mr-1 inline h-4 w-4" />}
                {t(`profile.sections.${s.key}`)}
                {unsaved && <span className="ml-1 font-semibold">• {t("profile.unsaved")}</span>}
              </button>
            );
          })}
        </nav>
      </Card>

      <Card>
        <p className="eyebrow">{t("profile.step", { n: step + 1, total: sections.length })}</p>
        <h2 className="mb-1 text-lg font-semibold">{t(`profile.sections.${section.key}`)}</h2>
        <p className="mb-4 text-sm text-muted-foreground">{t("profile.requiredNote")}</p>
        {/* The SGPA / CGPA guide only when grade questions are asked (not at school). */}
        {section.fields.some((f) => f.field === "grade_system") && <GradeScaleHelper />}
        {newQuestions && (
          <p role="status" className="mb-4 flex items-center gap-2 rounded-md bg-primary-soft p-3 text-sm text-primary">
            <Info aria-hidden="true" className="h-4 w-4" /> {t("profile.newQuestions")}
          </p>
        )}
        <form
          noValidate
          className="grid gap-4 md:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            void saveSection();
          }}
        >
          {current.fields.map((f) => {
            const id = `pf-${f.field}`;
            const hint = i18n.exists(`hints.${f.field}`) ? t(`hints.${f.field}`) : "";
            const fieldErrors = errors.filter((e) => e.field === f.field);
            const choices = f.type === "boolean" ? ["true", "false"] : f.values;
            return (
              <div key={f.field}>
                <label htmlFor={id} className="text-sm font-medium">
                  {t(`fields.${f.field}`, f.field)}
                  {f.unit === "INR" ? " (₹)" : f.unit === "percent" ? " (%)" : ""}
                  {f.required && !f.locked && (
                    <span className="text-fail" aria-label={t("profile.required")}>
                      {" "}
                      *
                    </span>
                  )}
                </label>
                {hint && (
                  <p id={`${id}-hint`} className="mt-0.5 text-xs text-muted-foreground">
                    {hint}
                  </p>
                )}
                {f.locked ? (
                  <p id={id} className="mt-1 flex min-h-11 items-center gap-2 rounded-md border border-border bg-muted px-3">
                    <Lock aria-hidden="true" className="h-4 w-4 text-muted-foreground" />
                    {f.type === "boolean" ? t(f.value ? "common.yes" : "common.no") : optionLabel(f, display(f.value))}
                  </p>
                ) : choices ? (
                  <select
                    id={id}
                    aria-describedby={hint ? `${id}-hint` : undefined}
                    aria-invalid={fieldErrors.length > 0 || undefined}
                    className="mt-1 block min-h-11 w-full rounded-md border border-border bg-background px-3"
                    value={draft[f.field] ?? ""}
                    onChange={(e) => change(f.field, e.target.value)}
                  >
                    <option value="">{t("questions.notAnswered")}</option>
                    {choices.map((v) => (
                      <option key={v} value={v}>
                        {optionLabel(f, v)}
                      </option>
                    ))}
                  </select>
                ) : (
                  <Input
                    id={id}
                    aria-describedby={hint ? `${id}-hint` : undefined}
                    aria-invalid={fieldErrors.length > 0 || undefined}
                    className="mt-1"
                    type={f.type === "integer" || f.type === "number" ? "number" : f.type === "date" ? "date" : "text"}
                    inputMode={f.type === "integer" ? "numeric" : f.type === "number" ? "decimal" : undefined}
                    step={f.type === "number" ? "any" : undefined}
                    min={f.min ?? undefined}
                    max={f.type === "date" && f.field === "date_of_birth" ? new Date().toISOString().slice(0, 10) : (f.max ?? undefined)}
                    value={draft[f.field] ?? ""}
                    onChange={(e) => change(f.field, e.target.value)}
                  />
                )}
                {fieldErrors.map((e) => (
                  <p key={e.code} role="alert" className="mt-1 text-sm text-fail">
                    {errorText(e)}
                  </p>
                ))}
                {f.source === "document" && f.document_type && (
                  <p className="mt-1 inline-flex items-center gap-1 text-xs text-muted-foreground">
                    <FileText aria-hidden="true" className="h-3 w-3" />
                    {t("profile.fromDocument", { doc: t(`docTypes.${f.document_type}`, f.document_type) })}
                  </p>
                )}
              </div>
            );
          })}
          <div className="flex flex-wrap gap-2 md:col-span-2">
            <Button
              type="button"
              variant="outline"
              disabled={step === 0}
              onClick={() => {
                setStep(step - 1);
                setErrors([]);
                setNewQuestions(false);
              }}
            >
              {t("profile.back")}
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {last ? t("profile.finish") : t("profile.saveNext")}
            </Button>
          </div>
          {errors.length > 0 && (
            <p role="alert" className="text-sm text-fail md:col-span-2">
              {t("profile.fixErrors")}
            </p>
          )}
          <p className="text-sm text-muted-foreground md:col-span-2">{t("questions.lowTrust")}</p>
          <div className="md:col-span-2">
            <FormError error={save.error} />
          </div>
        </form>
      </Card>
    </div>
  );
}
