/**
 * Assisted Government Scheme Application Workflow for a walk-in citizen:
 * 1. Consent (recorded at session start)
 * 2. Citizen Profile (live /profile-form + /profile-answers)
 * 3. Scheme Eligibility & Selection (Rule Engine + "Apply for Scheme" on applicable schemes)
 * 4. Documents & Extraction (checklist + upload + OCR/AI field review/edit/confirm + WhatChanged + Consistency)
 * 5. Application Autofill (profile + confirmed docs -> scheme-specific form)
 * 6. Application Review (complete review + citizen confirmation gate)
 * 7. Portal Handoff & Tracking (Draft/Prepared/Handed off + PDF sheet/ZIP pack + official link + real reference)
 * 8. Assistance Report (PDF + Print)
 * 9. End Session & Secure Cleanup
 */
import { useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  Download,
  FileText,
  Printer,
  ShieldAlert,
  Trash2,
  Upload,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { Disclaimer } from "@/components/Disclaimer";
import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type Status } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { FormField, Workspace } from "@/features/applications/api";
import type { WhatChanged } from "@/features/documents/api";
import { buildChecklist, checklistGroup, type ChecklistStatus } from "@/features/documents/checklist";
import {
  checklistPath,
  type OperatorSession,
  useEndSession,
  useExtendSession,
  useSaveSessionAnswers,
  useSessionConsistency,
  useSessionDocuments,
  useSessionProfileForm,
  useSessionResults,
  useSessionUpload,
  useSessionWorkspace,
} from "@/features/operator/api";
import {
  OperatorAutofillStep,
  OperatorPortalStep,
  OperatorReviewStep,
  SessionDocReviewCard,
  WhatChangedNote,
} from "@/features/operator/OperatorApplicationSteps";
import { type AnswerError, checkSection, serverErrors } from "@/features/profile/validate";
import {
  download,
  resultBucket,
  schemeName,
  type SchemeResult,
  STATUS_BADGE,
} from "@/features/results/api";
import { fill } from "@/features/results/roadmapText";
import { RulesReviewLabel } from "@/features/results/RulesReviewLabel";
import { TraceTree } from "@/features/results/TraceTree";
import { basedOn } from "@/features/results/valueStatus";
import { usePublishedSchemes } from "@/features/schemes/api";
import { cn } from "@/lib/utils";

const WORKFLOW_STEPS = [
  "consent",
  "profile",
  "eligibility",
  "documents",
  "autofill",
  "review",
  "portal",
  "report",
  "cleanup",
] as const;

const CHECKLIST_BADGE: Record<ChecklistStatus, Status> = {
  passed: "ok",
  check: "warn",
  to_confirm: "warn",
  reading: "warn",
  not_uploaded: "warn",
  expired: "fail",
  problem: "fail",
  failed: "fail",
};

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

export function OperatorSessionWorkflow({
  session,
  onBackToDashboard,
  onEnded,
  onExpired,
}: {
  session: OperatorSession;
  onBackToDashboard: () => void;
  onEnded: () => void;
  onExpired?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const [currentSession, setCurrentSession] = useState(session);
  const [step, setStep] = useState(1);
  const [stepsDone, setStepsDone] = useState<string[]>(["consent"]);
  const [selectedSchemeId, setSelectedSchemeId] = useState<string | null>(null);
  const [reportDelivered, setReportDelivered] = useState(false);

  const markStepDone = (key: string) =>
    setStepsDone((prev) => (prev.includes(key) ? prev : [...prev, key]));

  useEffect(() => {
    setCurrentSession(session);
  }, [session]);

  useEffect(() => {
    const ms = new Date(currentSession.expires_at).getTime() - Date.now();
    if (!Number.isFinite(ms)) return;
    if (ms <= 0) {
      queryClient.removeQueries({ queryKey: ["operator", currentSession.id] });
      void queryClient.invalidateQueries({ queryKey: ["operator", "dashboard"] });
      (onExpired ?? onEnded)();
      return;
    }
    const timer = window.setTimeout(() => {
      queryClient.removeQueries({ queryKey: ["operator", currentSession.id] });
      void queryClient.invalidateQueries({ queryKey: ["operator", "dashboard"] });
      setSelectedSchemeId(null);
      setReportDelivered(false);
      (onExpired ?? onEnded)();
    }, ms);
    return () => window.clearTimeout(timer);
  }, [currentSession.id, currentSession.expires_at, queryClient, onEnded, onExpired]);

  const profileForm = useSessionProfileForm(currentSession.id);
  const saveAnswers = useSaveSessionAnswers(currentSession.id);
  const documents = useSessionDocuments(currentSession.id);
  const upload = useSessionUpload(currentSession.id);
  const results = useSessionResults(currentSession.id, step >= 2);
  const consistency = useSessionConsistency(currentSession.id, step >= 3);
  const workspace = useSessionWorkspace(currentSession.id, selectedSchemeId);
  const schemes = usePublishedSchemes();
  const extend = useExtendSession();
  const end = useEndSession();

  const docs = documents.data ?? [];
  const nearExpiry = currentSession.minutes_remaining <= 10;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={`${t("operator.assistanceIdLabel")}: ${currentSession.assistance_id}`}
        title={t("operator.workflowTitle")}
        description={t("operator.workflowSubtitle")}
        actions={
          <div className="flex flex-wrap gap-2 print:hidden">
            <Button variant="outline" onClick={onBackToDashboard}>
              <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
              {t("operator.backToDashboard")}
            </Button>
            <Button variant="outline" disabled={end.isPending} onClick={() => setStep(8)}>
              <Trash2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
              {t("operator.endShort")}
            </Button>
          </div>
        }
      />

      <Disclaimer />

      {nearExpiry && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-warn/50 bg-warn-soft p-3 text-sm text-warn"
        >
          <span className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{t("operator.expiryWarning", { minutes: currentSession.minutes_remaining })}</span>
          </span>
          <Button
            variant="outline"
            disabled={extend.isPending}
            onClick={() =>
              extend.mutate(currentSession.id, { onSuccess: (updated) => setCurrentSession(updated) })
            }
          >
            {t("operator.extendSession")}
          </Button>
        </div>
      )}

      <nav aria-label={t("operator.stepsLabel")} className="print:hidden">
        <ol className="flex flex-wrap gap-2">
          {WORKFLOW_STEPS.map((key, idx) => {
            const requiresScheme = idx >= 4 && idx <= 6;
            const clickable = idx >= 1 && (!requiresScheme || Boolean(selectedSchemeId));
            const active = idx === step;
            const done = idx < step;
            return (
              <li key={key}>
                <button
                  type="button"
                  disabled={!clickable}
                  aria-current={active ? "step" : undefined}
                  onClick={() => clickable && setStep(idx)}
                  className={cn(
                    "rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors",
                    active
                      ? "bg-primary font-semibold text-primary-foreground"
                      : done
                        ? "bg-ok-soft text-ok hover:opacity-90"
                        : "bg-muted text-muted-foreground hover:bg-muted/80",
                    !clickable && "cursor-not-allowed opacity-60",
                  )}
                >
                  {idx + 1}. {t(`operator.steps.${key}`, key)}
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      {step === 1 && (
        <ProfileStep
          form={profileForm.data}
          isLoading={profileForm.isLoading}
          error={profileForm.error}
          save={saveAnswers}
          onNext={() => {
            markStepDone("profile");
            setStep(2);
          }}
        />
      )}

      {step === 2 && (
        <EligibilityStep
          schemes={schemes.data ?? []}
          selectedSchemeId={selectedSchemeId}
          onSelectScheme={setSelectedSchemeId}
          onApplyScheme={(schemeId) => {
            setSelectedSchemeId(schemeId);
            markStepDone("eligibility");
            setStep(3);
          }}
          results={results.data}
          isLoading={results.isLoading}
          error={results.error}
          onRefresh={() => void results.refetch()}
          onBack={() => setStep(1)}
          onNext={() => {
            markStepDone("eligibility");
            setStep(3);
          }}
        />
      )}

      {step === 3 && (
        <DocumentsStep
          sessionId={currentSession.id}
          schemes={schemes.data ?? []}
          selectedSchemeId={selectedSchemeId}
          onSelectScheme={setSelectedSchemeId}
          results={results.data}
          docs={docs}
          workspace={workspace.data}
          consistencyIssues={consistency.data?.issues ?? []}
          upload={upload}
          docsError={documents.error}
          onBack={() => setStep(2)}
          onNext={() => {
            markStepDone("documents");
            setStep(selectedSchemeId ? 4 : 7);
          }}
        />
      )}

      {step === 4 && selectedSchemeId && (
        <OperatorAutofillStep
          sessionId={currentSession.id}
          schemeId={selectedSchemeId}
          workspace={workspace.data}
          isLoading={workspace.isLoading}
          error={workspace.error}
          onBack={() => setStep(3)}
          onNext={() => {
            markStepDone("autofill");
            setStep(5);
          }}
        />
      )}

      {step === 5 && selectedSchemeId && (
        <OperatorReviewStep
          sessionId={currentSession.id}
          schemeId={selectedSchemeId}
          workspace={workspace.data}
          onBack={() => setStep(4)}
          onNext={() => {
            markStepDone("review");
            setStep(6);
          }}
        />
      )}

      {step === 6 && selectedSchemeId && (
        <OperatorPortalStep
          sessionId={currentSession.id}
          schemeId={selectedSchemeId}
          workspace={workspace.data}
          lang={i18n.language}
          onBack={() => setStep(5)}
          onNext={() => {
            markStepDone("portal");
            setStep(7);
          }}
        />
      )}

      {step === 7 && (
        <ReportStep
          session={currentSession}
          results={results.data}
          docs={docs}
          workspace={workspace.data}
          selectedSchemeId={selectedSchemeId}
          lang={i18n.language}
          reportDelivered={reportDelivered}
          onMarkDelivered={() => {
            markStepDone("report");
            setReportDelivered(true);
          }}
          onBack={() => setStep(selectedSchemeId ? 6 : 3)}
          onNext={() => {
            markStepDone("report");
            setStep(8);
          }}
        />
      )}

      {step === 8 && (
        <CleanupStep
          session={currentSession}
          reportDelivered={reportDelivered}
          endError={end.error}
          ending={end.isPending}
          onGoToReport={() => setStep(7)}
          onEnd={() => {
            if (window.confirm(t("operator.endConfirm"))) {
              end.mutate(
                { id: currentSession.id, stepsDone: [...stepsDone, "cleanup"] },
                {
                  onSuccess: () => {
                    setSelectedSchemeId(null);
                    setReportDelivered(false);
                    onEnded();
                  },
                },
              );
            }
          }}
        />
      )}
    </div>
  );
}

function ProfileStep({
  form,
  isLoading,
  error,
  save,
  onNext,
}: {
  form: ReturnType<typeof useSessionProfileForm>["data"];
  isLoading: boolean;
  error: unknown;
  save: ReturnType<typeof useSaveSessionAnswers>;
  onNext: () => void;
}) {
  const { t } = useTranslation();
  const [sectionIndex, setSectionIndex] = useState(0);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [dirty, setDirty] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<AnswerError[]>([]);

  const sections = form?.sections ?? [];
  const section = sections[Math.min(sectionIndex, Math.max(sections.length - 1, 0))];
  const allFields = sections.flatMap((s) => s.fields);
  const level = allFields.find((f) => f.field === "course_level")?.value;

  useEffect(() => {
    if (!form) return;
    setDraft((prev) => {
      const next = { ...prev };
      for (const s of form.sections)
        for (const f of s.fields) if (!dirty.has(f.field)) next[f.field] = display(f.value);
      return next;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [form]);

  if (isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (!form || !section) return <FormError error={error} />;

  const answerOf = (name: string) =>
    draft[name] ?? display(allFields.find((f) => f.field === name)?.value);
  const isShown = (f: FormField) =>
    !f.depends_on || (f.depends_values ?? []).includes(answerOf(f.depends_on));
  const current = { ...section, fields: section.fields.filter(isShown) };
  const last = sectionIndex >= sections.length - 1;

  const optionLabel = (f: FormField, v: string) => {
    if (f.type === "boolean") return t(v === "true" ? "common.yes" : "common.no");
    if (f.field === "course_year" && level === "hsc") return t(`values.course_year_hsc.${v}`, v);
    if (f.field === "school_class") return t("values.school_class", { n: v });
    return t(`values.${f.field}.${v}`, v);
  };

  async function handleSaveAndContinue(advanceToEligibility: boolean) {
    const local = checkSection(current.fields, draft, allFields);
    setErrors(local);
    if (local.length > 0) return;
    const body: Record<string, unknown> = {};
    for (const f of current.fields) {
      if (!f.locked) body[f.field] = toValue(f, draft[f.field] ?? "");
    }
    try {
      if (Object.keys(body).length > 0) {
        await save.mutateAsync({ answers: body, section: current.key });
      }
    } catch (err) {
      const fromServer = serverErrors(err);
      if (fromServer.length > 0) {
        setErrors(fromServer);
        save.reset();
      }
      return;
    }
    const nextDirty = new Set(dirty);
    for (const f of current.fields) nextDirty.delete(f.field);
    setDirty(nextDirty);
    if (advanceToEligibility || last) onNext();
    else setSectionIndex((i) => Math.min(i + 1, sections.length - 1));
  }

  return (
    <Card className="space-y-5">
      <div className="space-y-1">
        <h2 className="text-lg font-semibold">{t("operator.profile.title")}</h2>
        <p className="text-sm text-muted-foreground">{t("operator.profile.intro")}</p>
      </div>

      <div className="flex flex-wrap gap-2" role="tablist">
        {sections.map((s, idx) => (
          <button
            key={s.key}
            type="button"
            role="tab"
            aria-selected={idx === sectionIndex}
            onClick={() => setSectionIndex(idx)}
            className={cn(
              "rounded-md border px-3 py-1.5 text-sm font-medium",
              idx === sectionIndex
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-background hover:border-primary/50",
            )}
          >
            {t(`profile.sections.${s.key}`, s.key)}
          </button>
        ))}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        {current.fields.map((f) => {
          const val = draft[f.field] ?? "";
          const fieldErr = errors.find((e) => e.field === f.field);
          return (
            <label key={f.field} className="flex flex-col gap-1 text-sm">
              <span className="font-medium">
                {t(`fields.${f.field}`, f.field)}
                {f.required && <span className="ml-1 text-fail">*</span>}
              </span>
              {f.type === "enum" || f.type === "boolean" ? (
                <select
                  className="min-h-11 rounded-md border border-border bg-background px-3"
                  disabled={f.locked}
                  value={val}
                  onChange={(e) => {
                    setDraft({ ...draft, [f.field]: e.target.value });
                    setDirty(new Set(dirty).add(f.field));
                    setErrors(errors.filter((er) => er.field !== f.field));
                  }}
                >
                  <option value="">{t("common.select", "Select…")}</option>
                  {(f.type === "boolean" ? ["true", "false"] : (f.values ?? [])).map((opt) => (
                    <option key={opt} value={opt}>
                      {optionLabel(f, opt)}
                    </option>
                  ))}
                </select>
              ) : (
                <Input
                  type={f.type === "integer" || f.type === "number" ? "number" : f.type === "date" ? "date" : "text"}
                  disabled={f.locked}
                  value={val}
                  onChange={(e) => {
                    setDraft({ ...draft, [f.field]: e.target.value });
                    setDirty(new Set(dirty).add(f.field));
                    setErrors(errors.filter((er) => er.field !== f.field));
                  }}
                />
              )}
              {fieldErr && (
                <span className="text-xs text-fail">
                  {t(`profile.errors.${fieldErr.code}`, fieldErr.params)}
                </span>
              )}
            </label>
          );
        })}
      </div>

      <FormError error={save.error} />

      <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
        <div>
          {sectionIndex > 0 && (
            <Button variant="outline" onClick={() => setSectionIndex((i) => i - 1)}>
              {t("common.back", "Back")}
            </Button>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {!last && (
            <Button
              variant="outline"
              disabled={save.isPending}
              onClick={() => void handleSaveAndContinue(true)}
            >
              {t("operator.profile.skipToEligibility")}
            </Button>
          )}
          <Button disabled={save.isPending} onClick={() => void handleSaveAndContinue(false)}>
            {last ? t("operator.profile.saveAndCheck") : t("operator.profile.saveNextSection")}
          </Button>
        </div>
      </div>
    </Card>
  );
}

function EligibilityStep({
  schemes,
  selectedSchemeId,
  onSelectScheme,
  onApplyScheme,
  results,
  isLoading,
  error,
  onRefresh,
  onBack,
  onNext,
}: {
  schemes: NonNullable<ReturnType<typeof usePublishedSchemes>["data"]>;
  selectedSchemeId: string | null;
  onSelectScheme: (id: string | null) => void;
  onApplyScheme: (id: string) => void;
  results: ReturnType<typeof useSessionResults>["data"];
  isLoading: boolean;
  error: unknown;
  onRefresh: () => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const { t, i18n } = useTranslation();

  const shownResults: SchemeResult[] = (results?.results ?? []).filter((r) => {
    if (selectedSchemeId) return r.scheme_id === selectedSchemeId;
    return !(results?.other_level ?? []).includes(r.scheme_id);
  });

  const eligibleGroup = shownResults.filter(
    (r) => r.status === "ELIGIBLE" || r.status === "ELIGIBLE_BUT_DOCUMENT_ISSUES",
  );
  const needInfoGroup = shownResults.filter((r) => r.status === "CANNOT_DECIDE");
  const notEligibleGroup = shownResults.filter((r) => r.status === "NOT_ELIGIBLE");
  const orderedResults = [...eligibleGroup, ...needInfoGroup, ...notEligibleGroup];

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold">{t("operator.eligibility.title")}</h2>
            <p className="text-sm text-muted-foreground">{t("operator.eligibility.intro")}</p>
          </div>
          <Button variant="outline" onClick={onRefresh}>
            {t("operator.eligibility.rerun")}
          </Button>
        </div>

        <label className="flex flex-col gap-1 text-sm sm:max-w-md">
          <span className="font-medium">{t("operator.eligibility.selectScheme")}</span>
          <select
            className="min-h-11 rounded-md border border-border bg-background px-3"
            value={selectedSchemeId ?? ""}
            onChange={(e) => onSelectScheme(e.target.value || null)}
          >
            <option value="">{t("operator.eligibility.allSuitable")}</option>
            {schemes.map((s) => (
              <option key={s.scheme_id} value={s.scheme_id}>
                {schemeName(s.name, i18n.language)}
              </option>
            ))}
          </select>
        </label>
      </Card>

      {isLoading && <p aria-busy="true">{t("common.loading")}</p>}
      <FormError error={error} />

      {results && (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3" data-testid="eligibility-groups">
            <div className="rounded-lg border border-ok/30 bg-ok-soft p-3 text-sm">
              <p className="font-semibold text-ok">{t("operator.eligibility.groupEligible")}</p>
              <p className="text-2xl font-bold">{eligibleGroup.length}</p>
            </div>
            <div className="rounded-lg border border-warn/30 bg-warn-soft p-3 text-sm">
              <p className="font-semibold text-warn">{t("operator.eligibility.groupNeedInfo")}</p>
              <p className="text-2xl font-bold">{needInfoGroup.length}</p>
            </div>
            <div className="rounded-lg border border-border bg-muted/50 p-3 text-sm">
              <p className="font-semibold text-muted-foreground">
                {t("operator.eligibility.groupNotEligible")}
              </p>
              <p className="text-2xl font-bold">{notEligibleGroup.length}</p>
            </div>
          </div>
          {orderedResults.length === 0 ? (
            <Card>
              <p className="text-muted-foreground">{t("operator.eligibility.noMatching")}</p>
            </Card>
          ) : (
            orderedResults.map((r) => (
              <OperatorSchemeResultCard
                key={r.scheme_id}
                result={r}
                review={results.rules_review?.[r.scheme_id]}
                onApply={r.status !== "NOT_ELIGIBLE" ? () => onApplyScheme(r.scheme_id) : undefined}
              />
            ))
          )}
        </div>
      )}

      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="outline" onClick={onBack}>
          {t("common.back", "Back")}
        </Button>
        <Button onClick={onNext}>{t("operator.eligibility.toDocuments")}</Button>
      </div>
    </div>
  );
}

function OperatorSchemeResultCard({
  result,
  review,
  onApply,
}: {
  result: SchemeResult;
  review?: ReturnType<typeof RulesReviewLabel>["props"]["review"];
  onApply?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const bucket = resultBucket(result);
  const badgeLabel =
    bucket === "eligible_auto"
      ? t("results.eligibleAuto")
      : bucket === "eligible_manual" && result.status === "ELIGIBLE"
        ? t("results.eligibleManual")
        : t(`results.status.${result.status}`);
  const badgeTone: Status =
    bucket === "eligible_auto"
      ? "ok"
      : bucket === "eligible_manual"
        ? "warn"
        : STATUS_BADGE[result.status];

  return (
    <Card className="space-y-3" data-testid={`operator-scheme-${result.scheme_id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-base font-semibold">{schemeName(result.scheme_name, i18n.language)}</h3>
          <p className="text-xs text-muted-foreground">
            {[result.department, result.portal, result.synthetic ? t("results.synthetic") : null]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <RulesReviewLabel review={review} />
          <p className="text-xs text-muted-foreground">{t(`results.basedOn.${basedOn(result)}`)}</p>
        </div>
        <StatusBadge status={badgeTone} label={badgeLabel} />
      </div>

      {result.missing_fields.length > 0 && (
        <p className="text-sm text-warn">
          {t("results.missing", {
            fields: result.missing_fields.map((f) => t(`fields.${f}`, f)).join(", "),
          })}
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        <Button variant="outline" onClick={() => setOpen((v) => !v)}>
          {open ? t("operator.eligibility.hideReasons") : t("operator.eligibility.showReasons")}
        </Button>
        {onApply && (
          <Button onClick={onApply} data-testid={`apply-${result.scheme_id}`}>
            {t("operator.eligibility.applyForScheme")}
          </Button>
        )}
      </div>

      {open && <TraceTree node={result.trace} />}
    </Card>
  );
}

function DocumentsStep({
  sessionId,
  schemes,
  selectedSchemeId,
  onSelectScheme,
  results,
  docs,
  workspace,
  consistencyIssues,
  upload,
  docsError,
  onBack,
  onNext,
}: {
  sessionId: number;
  schemes: NonNullable<ReturnType<typeof usePublishedSchemes>["data"]>;
  selectedSchemeId: string | null;
  onSelectScheme: (id: string | null) => void;
  results: ReturnType<typeof useSessionResults>["data"];
  docs: NonNullable<ReturnType<typeof useSessionDocuments>["data"]>;
  workspace: Workspace | undefined;
  consistencyIssues: NonNullable<ReturnType<typeof useSessionConsistency>["data"]>["issues"];
  upload: ReturnType<typeof useSessionUpload>;
  docsError: unknown;
  onBack: () => void;
  onNext: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [changed, setChanged] = useState<WhatChanged | null>(null);

  const detailed = workspace?.detailed_checklist ?? [];
  const qualifications = workspace?.qualifications ?? [];
  const checklist = results
    ? buildChecklist(
        results.results,
        docs,
        false,
        selectedSchemeId,
        results.not_relevant,
        results.other_level,
      ).sort((a, b) => checklistGroup(a) - checklistGroup(b))
    : [];

  return (
    <div className="space-y-4">
      <div
        role="note"
        className="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm"
      >
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        <span>{t("operator.studentMustConfirm")}</span>
      </div>

      <Card className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">{t("operator.documents.title")}</h2>
            <p className="text-sm text-muted-foreground">{t("operator.documents.intro")}</p>
          </div>
          <label className="flex flex-col gap-1 text-sm">
            <span className="font-medium">{t("operator.eligibility.selectScheme")}</span>
            <select
              className="min-h-10 rounded-md border border-border bg-background px-2"
              value={selectedSchemeId ?? ""}
              onChange={(e) => onSelectScheme(e.target.value || null)}
            >
              <option value="">{t("operator.eligibility.allSuitable")}</option>
              {schemes.map((s) => (
                <option key={s.scheme_id} value={s.scheme_id}>
                  {schemeName(s.name, i18n.language)}
                </option>
              ))}
            </select>
          </label>
        </div>

        <label className="flex cursor-pointer flex-col gap-1.5 rounded-lg border border-dashed border-border p-4 hover:border-primary/60">
          <span className="inline-flex items-center gap-2 text-sm font-medium">
            <Upload className="h-4 w-4" aria-hidden="true" />
            {t("operator.upload")}
          </span>
          <input
            type="file"
            accept="image/*,application/pdf"
            capture="environment"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) upload.mutate(file);
              e.target.value = "";
            }}
          />
        </label>
        {upload.isPending && <p aria-busy="true">{t("documents.reading")}</p>}
        <FormError error={upload.error ?? docsError} />
      </Card>

      {changed && <WhatChangedNote changed={changed} />}
      {consistencyIssues.length > 0 && (
        <Card className="space-y-2 border-warn/50 bg-warn-soft">
          <h3 className="font-semibold text-warn">{t("consistency.title", "Conflicts found")}</h3>
          <ul className="list-disc pl-5 text-sm">
            {consistencyIssues.map((issue, idx) => (
              <li key={`${issue.code}-${idx}`}>
                {t(`consistency.issues.${issue.code}.title`, issue.code)}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card className="space-y-3">
        <h3 className="font-semibold">{t("operator.documents.checklistTitle")}</h3>
        {detailed.length > 0 ? (
          <ul className="divide-y divide-border" data-testid="detailed-checklist">
            {detailed.map((item) => (
              <li key={item.key} className="space-y-1.5 py-3 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{item.title}</span>
                    {item.qualification_ref && (
                      <span className="rounded bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                        {item.qualification_ref}
                      </span>
                    )}
                    <span className="rounded bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                      {item.requirement}
                    </span>
                    {item.multiple && (
                      <span className="rounded bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                        Multiple files allowed
                      </span>
                    )}
                    {item.reused && (
                      <StatusBadge status="ok" label="Reused from session" />
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <StatusBadge
                      status={item.upload_status === "uploaded" ? "ok" : "warn"}
                      label={item.upload_status}
                    />
                    <StatusBadge
                      status={
                        item.extraction_status === "extracted"
                          ? "ok"
                          : item.extraction_status === "failed"
                            ? "fail"
                            : "warn"
                      }
                      label={item.extraction_status}
                    />
                    <StatusBadge
                      status={item.review_status === "confirmed" ? "ok" : "warn"}
                      label={item.review_status}
                    />
                  </div>
                </div>
                <p className="text-sm text-foreground">{item.instructions}</p>
                <p className="text-xs text-muted-foreground">
                  {item.reason} · Formats: {item.supported_formats.join(", ")} · Max {item.max_size_mb} MB (pack {item.pack_max_kb} KB)
                </p>
              </li>
            ))}
          </ul>
        ) : checklist.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("operator.documents.noChecklist")}</p>
        ) : (
          <ul className="divide-y divide-border">
            {checklist.map((row) => (
              <li key={row.type} className="space-y-1.5 py-3 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{t(`docTypes.${row.type}`, row.type)}</span>
                    <span className="rounded bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                      {row.mandatoryFor.length > 0 ? t("checklist.mandatory") : t("checklist.optional")}
                    </span>
                  </div>
                  <StatusBadge
                    status={CHECKLIST_BADGE[row.status]}
                    label={t(`checklist.status.${row.status}`)}
                  />
                </div>
                {row.issues.length > 0 && (
                  <ul className="list-disc pl-5 text-sm text-fail">
                    {row.issues.map((issue) => (
                      <li key={issue}>{t(`consistency.issues.${issue}.title`, issue)}</li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      {qualifications.length > 0 && (
        <Card className="space-y-2" data-testid="qualification-records">
          <h3 className="font-semibold">Extracted academic qualifications (separate records)</h3>
          <ul className="divide-y divide-border text-sm">
            {qualifications.map((q) => (
              <li key={q.document_id} className="flex flex-wrap items-center justify-between gap-2 py-2 first:pt-0 last:pb-0">
                <div>
                  <span className="font-semibold uppercase">{q.qualification_level}</span>
                  {q.course ? ` · ${q.course}` : ""}
                  {q.board_or_university ? ` · ${q.board_or_university}` : ""}
                  {q.passing_year ? ` · ${q.passing_year}` : ""}
                  {q.percentage !== null ? ` · ${q.percentage}%` : ""}
                  {q.cgpa !== null ? ` · CGPA ${q.cgpa}` : ""}
                </div>
                <StatusBadge status={q.confirmed ? "ok" : "warn"} label={q.confirmed ? "Confirmed" : "Needs review"} />
              </li>
            ))}
          </ul>
        </Card>
      )}

      {docs.length > 0 && (
        <Card className="space-y-3">
          <h3 className="font-semibold">{t("operator.documents.uploadedFiles")}</h3>
          {docs.map((d) => (
            <SessionDocReviewCard
              key={d.id}
              sessionId={sessionId}
              doc={d}
              onConfirmed={(c) => setChanged(c)}
            />
          ))}
        </Card>
      )}

      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="outline" onClick={onBack}>
          {t("common.back", "Back")}
        </Button>
        <Button onClick={onNext}>
          {selectedSchemeId ? t("operator.documents.toAutofill") : t("operator.documents.toReport")}
        </Button>
      </div>
    </div>
  );
}

function ReportStep({
  session,
  results,
  docs,
  workspace,
  selectedSchemeId,
  lang,
  reportDelivered,
  onMarkDelivered,
  onBack,
  onNext,
}: {
  session: OperatorSession;
  results: ReturnType<typeof useSessionResults>["data"];
  docs: NonNullable<ReturnType<typeof useSessionDocuments>["data"]>;
  workspace: Workspace | undefined;
  selectedSchemeId: string | null;
  lang: string;
  reportDelivered: boolean;
  onMarkDelivered: () => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const { t } = useTranslation();

  const shownResults = (results?.results ?? []).filter((r) =>
    selectedSchemeId ? r.scheme_id === selectedSchemeId : !(results?.other_level ?? []).includes(r.scheme_id),
  );
  const checklist = results
    ? buildChecklist(
        results.results,
        docs,
        false,
        selectedSchemeId,
        results.not_relevant,
        results.other_level,
      )
    : [];

  return (
    <div className="space-y-4">
      <div
        role="note"
        className="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm"
      >
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        <span>{t("operator.studentMustConfirm")}</span>
      </div>
      <Card className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold">{t("operator.report.title")}</h2>
            <p className="text-sm text-muted-foreground">
              {t("operator.assistanceIdLabel")}:{" "}
              <span className="font-mono font-semibold text-foreground">{session.assistance_id}</span>
            </p>
            {workspace && (
              <p className="text-sm text-muted-foreground">
                {t("apply.prepStatus." + workspace.stage, workspace.stage)}
                {workspace.official_reference ? ` · Ref: ${workspace.official_reference}` : ""}
              </p>
            )}
          </div>
          {reportDelivered && <StatusBadge status="ok" label={t("operator.report.deliveredBadge")} />}
        </div>

        <div className="flex flex-wrap gap-2 print:hidden">
          <Button
            onClick={() => {
              onMarkDelivered();
              void download(checklistPath(session.id, lang), `precheck_${session.assistance_id}.pdf`);
            }}
          >
            <Download className="mr-2 h-4 w-4" aria-hidden="true" />
            {t("operator.checklist")}
          </Button>
          <Button
            variant="outline"
            onClick={() => {
              onMarkDelivered();
              window.print();
            }}
          >
            <Printer className="mr-2 h-4 w-4" aria-hidden="true" />
            {t("operator.report.print")}
          </Button>
        </div>

        <div className="space-y-3 border-t border-border pt-4">
          <h3 className="flex items-center gap-2 font-semibold">
            <ClipboardCheck className="h-4 w-4" aria-hidden="true" />
            {t("operator.results")}
          </h3>
          <ul className="space-y-2">
            {shownResults.map((r) => (
              <li
                key={r.scheme_id}
                className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2 text-sm"
              >
                <span>{schemeName(r.scheme_name, lang)}</span>
                <StatusBadge status={STATUS_BADGE[r.status]} label={t(`results.status.${r.status}`)} />
              </li>
            ))}
          </ul>
        </div>

        <div className="space-y-2 border-t border-border pt-4">
          <h3 className="flex items-center gap-2 font-semibold">
            <FileText className="h-4 w-4" aria-hidden="true" />
            {t("operator.documents.checklistTitle")}
          </h3>
          <ul className="space-y-1.5 text-sm">
            {checklist.map((row) => (
              <li key={row.type} className="flex flex-wrap items-center justify-between gap-2">
                <span>{t(`docTypes.${row.type}`, row.type)}</span>
                <StatusBadge
                  status={CHECKLIST_BADGE[row.status]}
                  label={t(`checklist.status.${row.status}`)}
                />
              </li>
            ))}
          </ul>
        </div>

        {results && results.roadmap.length > 0 && (
          <div className="space-y-2 border-t border-border pt-4">
            <h3 className="font-semibold">{t("operator.todo")}</h3>
            <ul className="list-disc pl-5 text-sm">
              {results.roadmap.map((item) => {
                const text = item.text[lang as "en" | "mr" | "hi"] ?? item.text.en;
                return text ? <li key={item.key}>{fill(text.title, item, t)}</li> : null;
              })}
            </ul>
          </div>
        )}
      </Card>

      <div className="flex flex-wrap justify-between gap-2 print:hidden">
        <Button variant="outline" onClick={onBack}>
          {t("common.back", "Back")}
        </Button>
        <Button onClick={onNext}>{t("operator.report.toEnd")}</Button>
      </div>
    </div>
  );
}

function CleanupStep({
  session,
  reportDelivered,
  endError,
  ending,
  onGoToReport,
  onEnd,
}: {
  session: OperatorSession;
  reportDelivered: boolean;
  endError: unknown;
  ending: boolean;
  onGoToReport: () => void;
  onEnd: () => void;
}) {
  const { t } = useTranslation();

  return (
    <Card className="max-w-2xl space-y-4">
      <div className="flex items-start gap-3">
        <CheckCircle2 className="mt-0.5 h-6 w-6 text-primary" aria-hidden="true" />
        <div className="space-y-1">
          <h2 className="text-lg font-semibold">{t("operator.cleanup.title")}</h2>
          <p className="text-sm text-muted-foreground">
            {t("operator.cleanup.body", { id: session.assistance_id })}
          </p>
        </div>
      </div>

      {!reportDelivered && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-warn/50 bg-warn-soft p-3 text-sm text-warn"
        >
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <div className="space-y-2">
            <p className="font-medium">{t("operator.cleanup.notDeliveredWarning")}</p>
            <Button variant="outline" onClick={onGoToReport}>
              {t("operator.cleanup.backToReport")}
            </Button>
          </div>
        </div>
      )}

      <FormError error={endError} />

      <div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={ending} onClick={onEnd}>
          <Trash2 className="mr-2 h-4 w-4" aria-hidden="true" />
          {t("operator.end")}
        </Button>
      </div>
    </Card>
  );
}
