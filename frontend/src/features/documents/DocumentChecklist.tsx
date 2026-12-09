/**
 * "Which documents do I need?" — built only from real data:
 *   * required documents  = `document_checks` of each published scheme, as returned by
 *     the rule engine (GET /api/results); nothing is hard-coded here,
 *   * upload/reading state = the student's documents (GET /api/documents).
 * By default it uses the schemes relevant to the student (their education level, stream,
 * ... — see backend app/profile/relevance.py) that are not "not eligible"; the student can
 * add not-eligible schemes of their own level. One row per document type, however many
 * schemes ask for it: a simple name, what the document shows, its status and the next step.
 * Which schemes ask for it, with their official wording, is folded away in one line.
 *
 * Status of a document type (worst first):
 *   problem / expired  a rule check failed (e.g. wrong financial year, expired)
 *   failed             we could not read the upload
 *   not_uploaded       no document of this type yet
 *   reading            uploaded, being read
 *   to_confirm         read, the student has not confirmed the values yet
 *   check              passes, but something should be looked at (warning)
 *   passed             passes every check of the schemes that need it
 * "passed" means our pre-check found no problem; it is NOT an official verification.
 */
import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  Clock3,
  FileWarning,
  type LucideIcon,
  Upload,
  XCircle,
} from "lucide-react";
import { Fragment, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { Card } from "@/components/ui/card";
import { useProfileForm } from "@/features/applications/api";
import type { StudentDocument } from "@/features/documents/api";
import { issueLabel } from "@/features/institute/api";
import { schemeName, useResults } from "@/features/results/api";
import { cn } from "@/lib/utils";

import {
  buildChecklist,
  checklistGroup,
  type ChecklistRow,
  type ChecklistStatus,
  levelHint,
  MULTI_PAGE_DOC_TYPES,
  NEXT_COUNT,
  schemesInChecklist,
  type StudyLevel,
} from "./checklist";

const LOOK: Record<ChecklistStatus, { icon: LucideIcon; className: string }> = {
  problem: { icon: XCircle, className: "bg-fail-soft text-fail border-fail/40" },
  expired: { icon: FileWarning, className: "bg-fail-soft text-fail border-fail/40" },
  failed: { icon: XCircle, className: "bg-fail-soft text-fail border-fail/40" },
  not_uploaded: { icon: CircleDashed, className: "bg-muted text-muted-foreground border-border" },
  reading: { icon: Clock3, className: "bg-primary-soft text-primary border-primary/30" },
  to_confirm: { icon: AlertTriangle, className: "bg-warn-soft text-warn border-warn/40" },
  check: { icon: AlertTriangle, className: "bg-warn-soft text-warn border-warn/40" },
  passed: { icon: CheckCircle2, className: "bg-ok-soft text-ok border-ok/40" },
};

type Filter = "all" | "todo" | "done";

export function DocumentChecklist({ documents }: { documents: StudentDocument[] }) {
  const { t, i18n } = useTranslation();
  const results = useResults();
  const [includeAll, setIncludeAll] = useState(false);
  const [filter, setFilter] = useState<Filter>("all");
  // Step 4: ask for a few documents at a time; the rest are one click away.
  const [expanded, setExpanded] = useState(false);
  // One scheme at a time (?scheme=<id>, e.g. from "Prepare documents" on a result card).
  const [params, setParams] = useSearchParams();
  const onlyScheme = params.get("scheme");
  const profile = useProfileForm();
  const study = useMemo<StudyLevel>(
    () => Object.fromEntries((profile.data?.sections ?? []).flatMap((s) => s.fields).map((f) => [f.field, f.value])),
    [profile.data],
  );

  // Re-run the rule engine whenever an upload appears, finishes reading or is confirmed.
  const signature = documents.map((d) => `${d.id}:${d.status}:${d.confirmed}:${d.doc_type}`).join("|");
  const { refetch } = results;
  useEffect(() => {
    void refetch();
  }, [signature, refetch]);

  const notRelevant = results.data?.not_relevant;
  const otherLevel = results.data?.other_level;
  const rows = useMemo(
    () => buildChecklist(results.data?.results ?? [], documents, includeAll, onlyScheme, notRelevant, otherLevel),
    [results.data, documents, includeAll, onlyScheme, notRelevant, otherLevel],
  );

  if (results.isLoading) return <Card aria-busy="true">{t("common.loading")}</Card>;
  if (results.error || !results.data) return <FormError error={results.error} />;

  const names = Object.fromEntries(results.data.results.map((r) => [r.scheme_id, schemeName(r.scheme_name, i18n.language)]));
  // Required = needed by a scheme the student may still get (never by a not-eligible one).
  const mandatory = rows.filter((r) => r.stillPossibleFor.length > 0);
  const done = mandatory.filter((r) => r.status === "passed" || r.status === "check").length;
  const pct = mandatory.length ? Math.round((100 * done) / mandatory.length) : 0;
  const isDone = (r: ChecklistRow) => r.status === "passed" || r.status === "check";
  const filtered = rows.filter((r) => filter === "all" || (filter === "done" ? isDone(r) : !isDone(r)));
  const toUpload = filtered.filter((r) => checklistGroup(r) === 1);
  const fewAtATime = !onlyScheme && !expanded && toUpload.length > NEXT_COUNT;
  const hiddenTypes = new Set(fewAtATime ? toUpload.slice(NEXT_COUNT).map((r) => r.type) : []);
  const shown = filtered.filter((r) => !hiddenTypes.has(r.type));
  const firstToUpload = !onlyScheme ? toUpload[0]?.type : undefined;
  const considered = schemesInChecklist(results.data.results, includeAll, onlyScheme, notRelevant, otherLevel).size;
  // The scheme picker lists the schemes for the student's own education level only.
  const schemeOptions = results.data.results
    .filter((r) => !(otherLevel ?? []).includes(r.scheme_id) || r.scheme_id === onlyScheme)
    .sort((a, b) => (names[a.scheme_id] ?? "").localeCompare(names[b.scheme_id] ?? ""));
  const fyText = (fy: string) => t(`checklist.financialYear.${fy}`, fy);

  return (
    <Card className="p-0">
      <div className="border-b border-border p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="text-xl font-semibold">{t("checklist.title")}</h2>
            <p className="text-sm text-muted-foreground">
              {onlyScheme ? t("checklist.basisScheme") : t("checklist.basis", { count: considered })}
            </p>
          </div>
          {mandatory.length > 0 && (
            <p className="text-sm font-medium text-primary" data-testid="checklist-progress">
              {t("checklist.progress", { done, total: mandatory.length })}
            </p>
          )}
        </div>
        {mandatory.length > 0 && (
          <div
            className="mt-4 h-2.5 overflow-hidden rounded-full bg-muted"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
            aria-label={t("checklist.progressLabel")}
          >
            <div className="h-full rounded-full bg-ok transition-all" style={{ width: `${pct}%` }} />
          </div>
        )}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {(["all", "todo", "done"] as Filter[]).map((f) => (
            <button
              key={f}
              type="button"
              aria-pressed={filter === f}
              onClick={() => setFilter(f)}
              className={cn(
                "min-h-9 rounded-full border px-3 text-sm font-medium",
                filter === f ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card hover:bg-muted",
              )}
            >
              {t(`checklist.filter.${f}`)}
            </button>
          ))}
          {!onlyScheme && (
            <label className="ml-auto flex items-center gap-2 text-sm">
              <input type="checkbox" checked={includeAll} onChange={(e) => setIncludeAll(e.target.checked)} className="h-4 w-4" />
              {t("checklist.includeAll")}
            </label>
          )}
        </div>
        <label className="mt-4 block text-sm font-medium" htmlFor="checklist-scheme">
          {t("checklist.schemeLabel")}
        </label>
        <select
          id="checklist-scheme"
          className="mt-1 block min-h-11 w-full rounded-md border border-border bg-background px-3 text-sm"
          value={onlyScheme ?? ""}
          onChange={(e) => {
            const next = new URLSearchParams(params);
            if (e.target.value) next.set("scheme", e.target.value);
            else next.delete("scheme");
            setParams(next, { replace: true });
          }}
        >
          <option value="">{t("checklist.allSchemes")}</option>
          {schemeOptions.map((r) => (
            <option key={r.scheme_id} value={r.scheme_id}>
              {names[r.scheme_id]}
            </option>
          ))}
        </select>
      </div>

      {rows.length === 0 ? (
        <div className="space-y-3 p-6" data-testid="checklist-empty">
          <p className="text-muted-foreground">{considered === 0 ? t("checklist.emptyProfile") : t("checklist.empty")}</p>
          {considered === 0 && (
            <Link to="/student/profile" className="inline-flex min-h-11 items-center font-medium text-primary hover:underline">
              {t("checklist.goProfile")}
            </Link>
          )}
        </div>
      ) : shown.length === 0 ? (
        <p className="p-6 text-muted-foreground">{t("checklist.noneInFilter")}</p>
      ) : (
        <ul className="divide-y divide-border">
          {shown.map((row) => {
            const look = LOOK[row.status];
            return (
              <Fragment key={row.type}>
                {row.type === firstToUpload && (
                  <li className="bg-primary/5 px-5 py-3" data-testid="checklist-start">
                    <p className="font-semibold">{t("checklist.startWith")}</p>
                    <p className="text-sm text-muted-foreground">{t("checklist.startWithHint")}</p>
                  </li>
                )}
              <li className="flex flex-col gap-3 p-5 sm:flex-row sm:items-start" data-testid={`checklist-${row.type}`}>
                <span className={cn("flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border", look.className)}>
                  <look.icon aria-hidden="true" className="h-5 w-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-semibold">{t(`docTypes.${row.type}`, row.type)}</h3>
                    <span className={cn("rounded-full border px-2 py-0.5 text-xs font-semibold", look.className)}>
                      {t(`checklist.status.${row.status}`)}
                    </span>
                    {!row.onlyNotEligible && (
                      <span className="rounded-full bg-muted px-2 py-0.5 text-xs">
                        {row.stillPossibleFor.length > 0 ? t("checklist.mandatory") : t("checklist.optional")}
                      </span>
                    )}
                    {MULTI_PAGE_DOC_TYPES.has(row.type) && (
                      <span className="rounded-full border border-border bg-background px-2 py-0.5 text-xs text-muted-foreground">
                        {t("checklist.allPagesBadge")}
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-sm font-medium" data-testid={`checklist-why-${row.type}`}>
                    {row.onlyNotEligible
                      ? t("checklist.onlyNotEligible")
                      : row.stillPossibleFor.length > 0
                        ? t("checklist.unlocks", { count: row.stillPossibleFor.length })
                        : t("checklist.optionalForCount", { count: row.optionalFor.length })}
                  </p>
                  {i18n.exists(`checklist.purpose.${row.type}`) && (
                    <p className="mt-1 text-sm text-muted-foreground">{t(`checklist.purpose.${row.type}`)}</p>
                  )}
                  {row.financialYear && (
                    <p className="mt-1 text-sm">{fyText(row.financialYear)}</p>
                  )}
                  {(() => {
                    const hint = levelHint(row.type, study);
                    return hint ? (
                      <p className="mt-1 text-sm text-primary" data-testid={`checklist-hint-${row.type}`}>
                        {t(`checklist.forYou.${hint.key}`, hint.params)}
                      </p>
                    ) : null;
                  })()}
                  {row.issues.length > 0 && (
                    <ul className="mt-2 flex flex-wrap gap-1">
                      {row.issues.map((code) => (
                        <li key={code} className="rounded bg-fail-soft px-2 py-0.5 text-xs text-fail">
                          {issueLabel(code, t)}
                        </li>
                      ))}
                    </ul>
                  )}
                  <p className="mt-2 text-sm">{t(`checklist.next.${row.status}`)}</p>
                  <SchemesDetail row={row} names={names} onlyScheme={onlyScheme} />
                </div>
                <div className="shrink-0">
                  {row.documentId !== null && row.status !== "not_uploaded" ? (
                    <a href={`#doc-${row.documentId}`} className="inline-flex min-h-11 items-center font-medium text-primary hover:underline">
                      {t("checklist.openDocument")}
                    </a>
                  ) : (
                    <a href="#upload" className="inline-flex min-h-11 items-center gap-1 font-medium text-primary hover:underline">
                      <Upload aria-hidden="true" className="h-4 w-4" />
                      {t("checklist.upload")}
                    </a>
                  )}
                </div>
              </li>
              </Fragment>
            );
          })}
        </ul>
      )}
      {(fewAtATime || (expanded && toUpload.length > NEXT_COUNT && !onlyScheme)) && (
        <div className="border-t border-border p-4">
          <button
            type="button"
            className="min-h-11 font-medium text-primary hover:underline"
            onClick={() => setExpanded((v) => !v)}
            data-testid="checklist-show-more"
          >
            {fewAtATime ? t("checklist.showMore", { count: hiddenTypes.size }) : t("checklist.showFewer")}
          </button>
        </div>
      )}
      <p className="border-t border-border p-4 text-xs text-muted-foreground">{t("checklist.note")}</p>
    </Card>
  );
}

/** "Needed for N schemes" — opens to the scheme names and their official wording. */
function SchemesDetail({
  row,
  names,
  onlyScheme,
}: {
  row: ChecklistRow;
  names: Record<string, string>;
  onlyScheme: string | null;
}) {
  const { t } = useTranslation();
  if (onlyScheme) {
    const note = row.notes.find((n) => n.scheme === onlyScheme)?.note;
    return note ? <p className="mt-1 text-sm text-muted-foreground">“{note}”</p> : null;
  }
  const ids = row.mandatoryFor.length > 0 ? row.mandatoryFor : row.optionalFor;
  const label =
    row.mandatoryFor.length > 0
      ? t("checklist.neededFor", { count: ids.length })
      : t("checklist.optionalForCount", { count: ids.length });
  return (
    <details className="mt-2 text-sm">
      <summary className="cursor-pointer text-muted-foreground">
        {label} · {t("checklist.whichSchemes")}
      </summary>
      <ul className="mt-1 space-y-1 pl-4">
        {ids.map((id) => {
          const note = row.notes.find((n) => n.scheme === id)?.note;
          return (
            <li key={id}>
              {names[id] ?? id}
              {note && <span className="text-muted-foreground"> — “{note}”</span>}
            </li>
          );
        })}
      </ul>
    </details>
  );
}
