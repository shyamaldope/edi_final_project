/**
 * Application preparation workspace for one scheme:
 *   eligibility & documents check -> prefilled & editable application form (saved as draft) ->
 *   manual checks & explicit approval -> downloadable prepared summary + hand-off to the
 *   OFFICIAL portal -> student-reported reference ID & portal status.
 * ClearElig never submits to government portals and never invents reference numbers.
 */
import {
  ArrowLeft,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  Lock,
  Save,
  ShieldAlert,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { Button, LinkButton } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  type ApplicationField,
  GOVERNMENT_STATUSES,
  type GovernmentStatus,
  type Workspace,
  shortDate,
  useWorkspace,
  useWorkspaceAction,
} from "@/features/applications/api";
import { AutofillStep } from "@/features/applications/AutofillStep";
import { ApplicationSheet } from "@/features/applications/ApplicationSheet";
import { fieldLabel } from "@/features/applications/sheetText";
import { ConversationalIntakePanel } from "@/features/intake/ConversationalIntakePanel";
import { schemeName } from "@/features/results/api";
import { STATUS_STYLE } from "@/features/schemes/status";
import { cn } from "@/lib/utils";

const DOC_STYLE: Record<string, string> = {
  ok: "text-ok",
  warning: "text-warn",
  missing: "text-fail",
  invalid: "text-fail",
  not_provided: "text-fail",
};

function Step({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card>
      <h2 className="mb-3 text-lg font-semibold">{title}</h2>
      {children}
    </Card>
  );
}

function ApplyIntakeToggle({ schemeId }: { schemeId: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div className="mb-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/30 bg-primary-soft/40 p-3">
        <div>
          <p className="text-sm font-semibold">{t("intake.title")}</p>
          <p className="text-xs text-muted-foreground">{t("intake.subtitle")}</p>
        </div>
        <Button type="button" variant={open ? "outline" : "default"} onClick={() => setOpen((v) => !v)} data-testid="toggle-apply-intake">
          {open ? t("intake.hideButton") : t("intake.openButton")}
        </Button>
      </div>
      {open && <ConversationalIntakePanel schemeId={schemeId} />}
    </div>
  );
}

function downloadSummary(w: Workspace, title: string) {
  const lines = [
    `ClearElig - Prepared Application Summary`,
    `Scheme: ${title} (${w.scheme_id} v${w.scheme_version})`,
    `Portal: ${w.portal ?? "-"} | Official Link: ${w.official_link ?? "-"}`,
    `Disclaimer: ${w.disclaimer}`,
    ``,
    `--- Prepared Fields ---`,
  ];
  for (const sec of w.sections ?? []) {
    lines.push(`[${sec.key}]`);
    for (const f of sec.fields) {
      lines.push(`  ${f.field}: ${f.value ?? "(missing)"} [${f.source ?? "missing"}]`);
    }
  }
  lines.push(``, `--- Documents ---`);
  for (const d of w.documents) {
    lines.push(`  ${d.type}: ${d.status} (${d.mandatory ? "mandatory" : "optional"})`);
  }
  if (w.manual_checks.length > 0) {
    lines.push(``, `--- Verify Manually on Portal ---`);
    for (const m of w.manual_checks) lines.push(`  - ${m}`);
  }
  const blob = new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${w.scheme_id}-prepared-application.txt`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** The profile field's name, else the form's own name ("account.full_name" has no
 * profile label, so the student saw the raw key; it is the form's "Applicant's name"). */
function editLabel(t: (k: string, o?: Record<string, unknown>) => string, f: ApplicationField) {
  return t(`fields.${f.field}`, { defaultValue: fieldLabel(t, f) });
}

function FieldInput({
  f,
  value,
  onChange,
}: {
  f: ApplicationField;
  value: unknown;
  onChange: (val: unknown) => void;
}) {
  const { t } = useTranslation();
  const label = editLabel(t, f);
  if (f.type === "boolean") {
    return (
      <label className="inline-flex min-h-11 items-center gap-2 text-sm">
        <input
          type="checkbox"
          className="h-5 w-5"
          aria-label={label}
          checked={Boolean(value)}
          onChange={(e) => onChange(e.target.checked)}
        />
        <span>{value ? t("common.yes") : t("common.no")}</span>
      </label>
    );
  }
  if (f.type === "enum" && f.values) {
    return (
      <select
        aria-label={label}
        value={value === null || value === undefined ? "" : String(value)}
        onChange={(e) => onChange(e.target.value || null)}
        className="block min-h-11 w-full max-w-sm rounded-md border border-border bg-background px-3 text-sm"
      >
        <option value="">--</option>
        {f.values.map((v) => (
          <option key={v} value={v}>
            {t(`values.${f.field}.${v}`, v)}
          </option>
        ))}
      </select>
    );
  }
  return (
    <Input
      aria-label={label}
      type={f.type === "integer" || f.type === "number" ? "number" : f.type === "date" ? "date" : "text"}
      step={f.type === "number" ? "any" : undefined}
      value={value === null || value === undefined ? "" : String(value)}
      onChange={(e) => {
        const raw = e.target.value;
        if (!raw) return onChange(null);
        if (f.type === "integer") return onChange(Number.parseInt(raw, 10));
        if (f.type === "number") return onChange(Number.parseFloat(raw));
        onChange(raw);
      }}
      className="max-w-sm"
    />
  );
}

export function ApplyPage() {
  const { schemeId = "" } = useParams();
  const { t, i18n } = useTranslation();
  const ws = useWorkspace(schemeId);
  const act = useWorkspaceAction(schemeId);
  const [confirmed, setConfirmed] = useState(false);
  const [reference, setReference] = useState("");
  const [refError, setRefError] = useState<string | null>(null);
  const [gov, setGov] = useState<GovernmentStatus | "">("");
  const [note, setNote] = useState("");
  const [draftEdits, setDraftEdits] = useState<Record<string, unknown>>({});
  const [savedNotice, setSavedNotice] = useState(false);

  useEffect(() => {
    setDraftEdits({});
    setSavedNotice(false);
  }, [schemeId]);

  if (ws.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (!ws.data) return <FormError error={ws.error} />;
  const w = ws.data;
  const handedOff = w.stage === "handed_off";
  const approvedOk = (w.stage === "approved" || handedOff) && !w.approval_stale;
  const prepStatus = w.preparation_status ?? w.stage;
  const sections = w.sections ?? [];

  const currentVal = (f: ApplicationField) =>
    Object.prototype.hasOwnProperty.call(draftEdits, f.field) ? draftEdits[f.field] : f.value;

  const saveDraft = (e: React.FormEvent) => {
    e.preventDefault();
    setSavedNotice(false);
    act.mutate(
      { action: "save_draft", draft: draftEdits },
      {
        onSuccess: () => {
          setDraftEdits({});
          setSavedNotice(true);
        },
      },
    );
  };

  return (
    <div className="space-y-6">
      <Link
        to={`/student/schemes/${w.scheme_id}`}
        className="inline-flex items-center gap-1 text-sm text-primary hover:underline"
      >
        <ArrowLeft aria-hidden="true" className="h-4 w-4" />
        {schemeName(w.scheme_name, i18n.language)}
      </Link>
      <PageHeader
        eyebrow={t("apply.eyebrow")}
        title={schemeName(w.scheme_name, i18n.language)}
        description={[w.department, w.portal, `${t("schemesX.rulesVersion")} v${w.scheme_version}`]
          .filter(Boolean)
          .join(" · ")}
      />

      <div className="grid gap-4 md:grid-cols-2">
        <Card className="p-4">
          <p className="eyebrow">{t("apply.prepStatusTitle")}</p>
          <p className="mt-1 text-lg font-semibold">
            {t(`apply.prepStatus.${prepStatus}`, t(`apply.stage.${w.stage}`))}
          </p>
          <p className="text-xs text-muted-foreground">
            {t("apply.localTitle")}: {t(`apply.stage.${w.stage}`)}
          </p>
        </Card>
        <Card className="p-4">
          <p className="eyebrow">{t("apply.govTitle")}</p>
          <p className="mt-1 text-lg font-semibold">{t(`apply.govStatus.${w.government_status}`)}</p>
          {w.official_reference && (
            <p className="text-sm text-muted-foreground">
              {t("apply.reference")}: <span className="font-mono">{w.official_reference}</span>
            </p>
          )}
        </Card>
      </div>

      <Step title={t("apply.steps.eligibility")}>
        <span
          className={cn(
            "rounded-full border px-2 py-0.5 text-sm font-semibold",
            STATUS_STYLE[w.eligibility],
          )}
        >
          {t(`results.status.${w.eligibility}`)}
        </span>
        <Link to="/student/results" className="ml-3 text-sm text-primary underline">
          {t("schemes.seeWhy")}
        </Link>
      </Step>

      <Step title={t("apply.steps.documents")}>
        {w.documents.length === 0 ? (
          <p className="text-muted-foreground">{t("apply.none")}</p>
        ) : (
          <ul className="space-y-2">
            {w.documents.map((d) => (
              <li
                key={d.type}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3"
              >
                <span>
                  {t(`docTypes.${d.type}`, d.type)}{" "}
                  <span className="text-xs text-muted-foreground">
                    ({d.mandatory ? t("checklist.mandatory") : t("checklist.optional")})
                  </span>
                </span>
                <span className={cn("text-sm font-semibold", DOC_STYLE[d.status])}>
                  {t(`apply.docStatus.${d.status}`)}
                </span>
              </li>
            ))}
          </ul>
        )}
        <LinkButton
          to={`/student?scheme=${encodeURIComponent(w.scheme_id)}#checklist`}
          variant="outline"
          className="mt-3"
        >
          {t("schemes.toChecklist")}
        </LinkButton>
      </Step>

      {sections.length > 0 ? (
        <Step title={t("apply.steps.form")}>
          <p className="mb-4 text-sm text-muted-foreground">{t("apply.formIntro")}</p>
          <ApplyIntakeToggle schemeId={w.scheme_id} />
          <form className="space-y-6" onSubmit={saveDraft}>
            {sections.map((sec) => (
              <div key={sec.key} className="space-y-3 rounded-lg border border-border p-4">
                <h3 className="font-semibold">{t(`apply.sections.${sec.key}`, sec.key)}</h3>
                <div className="space-y-4">
                  {sec.fields.map((f) => {
                    const val = currentVal(f);
                    const isMissing = val === null || val === undefined || val === "";
                    const srcLabel = f.source
                      ? f.source === "document"
                        ? t("apply.source.document", {
                            doc: t(`docTypes.${f.document_type ?? ""}`, f.document_type ?? ""),
                          })
                        : t(`apply.source.${f.source}`, f.source)
                      : null;
                    return (
                      <div
                        key={f.field}
                        className="flex flex-col gap-1 border-b border-border pb-3 last:border-0 last:pb-0"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-sm font-medium">
                            {editLabel(t, f)}
                            {f.unit ? ` (${f.unit})` : ""}
                            {f.required && (
                              <span className="ml-2 text-xs text-fail">* {t("apply.required")}</span>
                            )}
                          </span>
                          <div className="flex items-center gap-2">
                            {srcLabel && (
                              <span className="text-xs text-muted-foreground">{srcLabel}</span>
                            )}
                            {isMissing && (
                              <StatusBadge status="warn" label={t("apply.missing")} />
                            )}
                          </div>
                        </div>
                        {f.locked ? (
                          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                            <span className="inline-flex items-center gap-1.5 font-medium">
                              <Lock aria-hidden="true" className="h-3.5 w-3.5 text-muted-foreground" />
                              {typeof f.value === "boolean"
                                ? t(f.value ? "common.yes" : "common.no")
                                : t(`values.${f.field}.${String(f.value)}`, String(f.value ?? ""))}
                            </span>
                            <Link
                              to={`/student?scheme=${encodeURIComponent(w.scheme_id)}#checklist`}
                              className="text-xs text-primary underline"
                            >
                              {t("apply.editInDocs")}
                            </Link>
                          </div>
                        ) : (
                          <FieldInput
                            f={f}
                            value={val}
                            onChange={(v) => {
                              setSavedNotice(false);
                              setDraftEdits((prev) => ({ ...prev, [f.field]: v }));
                            }}
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
            <div className="flex flex-wrap items-center gap-3">
              <Button
                type="submit"
                disabled={Object.keys(draftEdits).length === 0 || act.isPending}
              >
                <Save aria-hidden="true" className="h-4 w-4" />
                {t("apply.saveDraft")}
              </Button>
              {savedNotice && <span className="text-sm text-ok">{t("apply.draftSaved")}</span>}
            </div>
          </form>
        </Step>
      ) : (
        <Step title={t("apply.steps.details")}>
          <p className="mb-3 text-sm text-muted-foreground">{t("apply.detailsIntro")}</p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <tbody>
                {w.fields.map((f) => (
                  <tr key={f.field} className="border-b border-border last:border-0">
                    <th scope="row" className="py-2 pr-4 font-medium">
                      {t(`fields.${f.field}`, f.field)}
                    </th>
                    <td className="py-2 pr-4">
                      {f.value === null || f.value === undefined ? (
                        <span className="font-semibold text-fail">{t("apply.missing")}</span>
                      ) : typeof f.value === "boolean" ? (
                        t(f.value ? "common.yes" : "common.no")
                      ) : (
                        t(`values.${f.field}.${String(f.value)}`, String(f.value))
                      )}
                    </td>
                    <td className="py-2 text-muted-foreground">
                      {f.source === "document"
                        ? t("apply.source.document", {
                            doc: t(`docTypes.${f.document_type ?? ""}`, f.document_type ?? ""),
                          })
                        : f.source
                          ? t(`apply.source.${f.source}`)
                          : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <LinkButton to="/student/profile" variant="outline" className="mt-3">
            {t("nav.profile")}
          </LinkButton>
        </Step>
      )}

      {sections.length > 0 && (
        <Step title={t("apply.sheet.step")}>
          <ApplicationSheet w={w} />
        </Step>
      )}

      <Step title={t("apply.steps.manual")}>
        <p className="mb-2 text-sm text-muted-foreground">{t("apply.manualIntro")}</p>
        {w.manual_checks.length === 0 ? (
          <p>{t("apply.none")}</p>
        ) : (
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {w.manual_checks.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        )}
      </Step>

      <Step title={t("apply.steps.approve")}>
        {w.approval_stale && (
          <p className="mb-3 rounded-lg bg-warn-soft p-3 text-sm text-warn">{t("apply.stale")}</p>
        )}
        {approvedOk && w.approved_at ? (
          <p className="flex items-center gap-2 text-ok">
            <CheckCircle2 aria-hidden="true" className="h-5 w-5" />{" "}
            {t("apply.approved", { date: shortDate(w.approved_at) })}
          </p>
        ) : w.blockers.length > 0 ? (
          <div className="rounded-lg bg-warn-soft p-3">
            <p className="font-semibold text-warn">{t("apply.blockersTitle")}</p>
            <ul className="mt-1 list-disc pl-5 text-sm">
              {w.blockers.map((b) => (
                <li key={b}>{t(`apply.blockers.${b}`, b)}</li>
              ))}
            </ul>
          </div>
        ) : (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              act.mutate({ action: "approve", confirm: confirmed });
            }}
          >
            <label className="flex min-h-11 items-center gap-2">
              <input
                type="checkbox"
                className="h-5 w-5"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              {t("apply.confirm")}
            </label>
            <Button type="submit" disabled={!confirmed || act.isPending}>
              {t("apply.approve")}
            </Button>
          </form>
        )}
      </Step>

      <Step title={t("apply.autofill.title")}>
        <AutofillStep w={w} />
      </Step>

      <Step title={t("apply.steps.handoff")}>
        <p className="mb-3 flex gap-2 text-sm text-muted-foreground">
          <ShieldAlert aria-hidden="true" className="h-5 w-5 shrink-0 text-primary" />
          {t("apply.handoffIntro")}
        </p>
        {w.official_link_is_general && (
          <p className="mb-3 rounded-md bg-warn-soft p-2 text-sm text-warn">
            {t("apply.generalPortalHelp")}
          </p>
        )}
        {(w.guideline_urls ?? []).length > 0 && (
          <ul className="mb-3 space-y-1 text-sm">
            {(w.guideline_urls ?? []).map((g) =>
              g.url ? (
                <li key={g.doc_id}>
                  <a
                    href={g.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-primary underline"
                  >
                    <FileText aria-hidden="true" className="h-4 w-4" />
                    {g.title ?? t("results.guidelines")}{" "}
                    <ExternalLink aria-hidden="true" className="h-3 w-3" />
                  </a>
                </li>
              ) : null,
            )}
          </ul>
        )}
        {w.handed_off_at && (
          <p className="mb-2 text-sm">
            {t("apply.handedOff", { date: shortDate(w.handed_off_at) })}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            disabled={!approvedOk || act.isPending}
            onClick={() =>
              act.mutate(
                { action: "hand_off" },
                {
                  onSuccess: (data) =>
                    data.official_link &&
                    window.open(data.official_link, "_blank", "noopener,noreferrer"),
                },
              )
            }
          >
            {t("apply.handoff")} <ExternalLink aria-hidden="true" className="ml-1 h-4 w-4" />
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => downloadSummary(w, schemeName(w.scheme_name, i18n.language))}
          >
            <Download aria-hidden="true" className="h-4 w-4" />
            {t("apply.downloadSummary")}
          </Button>
        </div>
      </Step>

      <Step title={t("apply.steps.track")}>
        {!handedOff ? (
          <p className="text-muted-foreground">{t("apply.govHelp")}</p>
        ) : (
          <div className="grid gap-6 md:grid-cols-2">
            <form
              className="space-y-2"
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                const trimmed = reference.trim();
                if (!/^[A-Za-z0-9/_-]{3,60}$/.test(trimmed)) {
                  setRefError(t("apply.referenceHelp"));
                  return;
                }
                setRefError(null);
                act.mutate({ action: "reference", reference: trimmed });
              }}
            >
              <label htmlFor="ref" className="text-sm font-medium">
                {t("apply.reference")}
              </label>
              <Input
                id="ref"
                value={reference}
                aria-invalid={Boolean(refError)}
                aria-describedby={refError ? "apply-ref-err" : undefined}
                placeholder={w.official_reference ?? ""}
                onChange={(e) => {
                  setReference(e.target.value);
                  if (refError) setRefError(null);
                }}
                maxLength={60}
              />
              <p className="text-xs text-muted-foreground">{t("apply.referenceHelp")}</p>
              {refError && (
                <p id="apply-ref-err" role="alert" className="text-xs font-medium text-fail">
                  {refError}
                </p>
              )}
              <Button type="submit" variant="outline" disabled={!reference.trim() || act.isPending}>
                {t("apply.saveReference")}
              </Button>
            </form>
            <form
              className="space-y-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (gov)
                  act.mutate({
                    action: "government_status",
                    status: gov,
                    note,
                  });
              }}
            >
              <label htmlFor="gov" className="text-sm font-medium">
                {t("apply.govTitle")}
              </label>
              <select
                id="gov"
                className="block min-h-11 w-full rounded-md border border-border bg-background px-3"
                value={gov || w.government_status}
                onChange={(e) => setGov(e.target.value as GovernmentStatus)}
              >
                {GOVERNMENT_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {t(`apply.govStatus.${s}`)}
                  </option>
                ))}
              </select>
              <label htmlFor="gov-note" className="text-sm">
                {t("apply.note")}
              </label>
              <Input
                id="gov-note"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                maxLength={500}
              />
              <p className="text-xs text-muted-foreground">
                {t("apply.govHelp")}
                {w.government_status_at
                  ? ` ${t("apply.lastUpdate", { date: shortDate(w.government_status_at) })}`
                  : ""}
              </p>
              <Button type="submit" variant="outline" disabled={!gov || act.isPending}>
                {t("apply.saveStatus")}
              </Button>
            </form>
          </div>
        )}
        {w.history.length > 0 && (
          <div className="mt-6">
            <h3 className="font-semibold">{t("apply.history")}</h3>
            <ol className="mt-2 space-y-1 text-sm">
              {w.history.map((h) => (
                <li key={`${h.at}-${h.event}`}>
                  <span className="text-muted-foreground">{shortDate(h.at)}</span> ·{" "}
                  {t(`apply.event.${h.event}`, h.event)}
                  {h.event === "reference_entered" ||
                  h.event === "government_status_reported" ? (
                    <span className="text-muted-foreground">
                      {" "}
                      (
                      {h.event === "government_status_reported"
                        ? t(`apply.govStatus.${h.detail ?? ""}`, h.detail ?? "")
                        : h.detail}
                      )
                    </span>
                  ) : null}
                </li>
              ))}
            </ol>
          </div>
        )}
      </Step>
      <FormError error={act.error} />
    </div>
  );
}
