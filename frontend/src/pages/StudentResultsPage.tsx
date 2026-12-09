/**
 * Student area, step 3 (SPEC F6-F9, F13): eligible schemes first with clear
 * automated vs. manual-verification buckets, filters, and direct application links.
 */
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  HelpCircle,
  Search,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { StatCard } from "@/components/StatCard";
import { StudentNav } from "@/components/StudentNav";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useApplications } from "@/features/applications/api";
import {
  type ResultBucket,
  download,
  resultBucket,
  schemeName,
  useResults,
} from "@/features/results/api";
import { QuestionsCard } from "@/features/results/QuestionsCard";
import { Roadmap } from "@/features/results/Roadmap";
import { SchemeCard } from "@/features/results/SchemeCard";
import { WhatIfPanel } from "@/features/results/WhatIfPanel";

type FilterBucket = "all" | ResultBucket;

export function StudentResultsPage() {
  const { t, i18n } = useTranslation();
  const results = useResults();
  const apps = useApplications();
  const [downloadError, setDownloadError] = useState<unknown>(null);
  const [bucket, setBucket] = useState<FilterBucket>("all");
  const [portal, setPortal] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [showOther, setShowOther] = useState(false);

  if (results.isLoading) {
    return (
      <>
        <StudentNav />
        <p aria-busy="true">{t("common.loading")}</p>
      </>
    );
  }
  if (results.error || !results.data) {
    return (
      <>
        <StudentNav />
        <FormError error={results.error} />
      </>
    );
  }
  const data = results.data;
  // Schemes whose official page is for another education level (e.g. degree-college
  // schemes for a Class 6 student) are listed apart, behind a toggle. This is catalogue
  // data; each card still shows the rule engine's own result.
  const otherLevel = new Set(data.other_level ?? []);
  const mine = data.results.filter((r) => !otherLevel.has(r.scheme_id));
  const listed = showOther ? data.results : mine;
  const count = (status: string) => mine.filter((r) => r.status === status).length;
  const bucketCount = (b: ResultBucket) => mine.filter((r) => resultBucket(r) === b).length;
  const prepByScheme = new Map(
    (Array.isArray(apps.data) ? apps.data : []).map((a) => [
      a.scheme_id,
      a.government_status === "approved" || a.government_status === "disbursed"
        ? "application_completed"
        : a.government_status !== "not_reported" || a.official_reference
          ? "submitted_on_portal"
          : a.stage === "approved" || a.stage === "handed_off"
            ? "ready_to_apply"
            : "preparation_in_progress",
    ]),
  );

  const portals = Array.from(
    new Set(listed.map((r) => r.portal).filter((p): p is string => Boolean(p))),
  );
  const q = query.trim().toLowerCase();
  const filtered = listed.filter((r) => {
    if (bucket !== "all" && resultBucket(r) !== bucket) return false;
    if (portal !== "all" && r.portal !== portal) return false;
    if (q) {
      const hay = `${schemeName(r.scheme_name, i18n.language)} ${r.department ?? ""} ${r.portal ?? ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const hasValidity =
    data.consistency.profile.values.has_caste_validity !== undefined ||
    data.results.some((r) =>
      r.document_checks.some(
        (c) => c.type === "caste_validity_certificate" && c.status === "ok",
      ),
    );

  const get = (path: string, name: string) => {
    setDownloadError(null);
    download(path, name).catch(setDownloadError);
  };

  const pendingToolsCount = data.roadmap.filter((i) => !i.done).length + data.questions.length;

  return (
    <div className="space-y-6">
      <div>
        <PageHeader
          eyebrow={t("results.eyebrow")}
          title={t("results.title")}
          description={t("results.intro")}
        />
        <StudentNav />
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <button
          type="button"
          className="text-left"
          onClick={() => setBucket((b) => (b === "eligible_auto" ? "all" : "eligible_auto"))}
        >
          <StatCard
            icon={CheckCircle2}
            tone="ok"
            label={t("results.eligibleAuto")}
            value={bucketCount("eligible_auto")}
          />
        </button>
        <button
          type="button"
          className="text-left"
          onClick={() => setBucket((b) => (b === "eligible_manual" ? "all" : "eligible_manual"))}
        >
          <StatCard
            icon={AlertTriangle}
            tone="warn"
            label={t("results.eligibleManual")}
            value={bucketCount("eligible_manual")}
          />
        </button>
        <button
          type="button"
          className="text-left"
          onClick={() => setBucket((b) => (b === "need_info" ? "all" : "need_info"))}
        >
          <StatCard
            icon={HelpCircle}
            label={t("results.stat.needInfo")}
            value={bucketCount("need_info")}
          />
        </button>
        <button
          type="button"
          className="text-left"
          onClick={() => setBucket((b) => (b === "not_eligible" ? "all" : "not_eligible"))}
        >
          <StatCard
            icon={XCircle}
            tone="fail"
            label={t("results.stat.notEligible")}
            value={bucketCount("not_eligible")}
          />
        </button>
      </div>

      <Card className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-sm text-muted-foreground" data-testid="summary">
              {t("results.summary", {
                ready: count("ELIGIBLE"),
                issues: count("ELIGIBLE_BUT_DOCUMENT_ISSUES"),
                unknown: count("CANNOT_DECIDE"),
                total: mine.length,
              })}
            </p>
            <p className="text-lg font-semibold" data-testid="benefit-total">
              {t("results.benefitTotal", {
                amount: `₹${data.benefit.total_verified.toLocaleString("en-IN")}`,
              })}
            </p>
            {data.benefit.schemes_without_verified_amount.length > 0 && (
              <p className="text-xs text-muted-foreground">
                {t("results.benefitMissing", {
                  count: data.benefit.schemes_without_verified_amount.length,
                })}
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              onClick={() =>
                get(`/api/results/report.pdf?lang=${i18n.language}`, "readiness-report.pdf")
              }
            >
              <Download aria-hidden="true" className="h-4 w-4" />
              {t("results.downloadReport")}
            </Button>
            <Button
              variant="outline"
              onClick={() => get("/api/results/upload-pack.zip", "upload-pack.zip")}
            >
              <Download aria-hidden="true" className="h-4 w-4" />
              {t("results.downloadPack")}
            </Button>
            {pendingToolsCount > 0 && (
              <a
                href="#action-tools"
                className="inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm font-medium hover:bg-muted"
              >
                {t("results.jumpTools", { count: pendingToolsCount })}
              </a>
            )}
          </div>
        </div>
        <p className="rounded-md bg-warn-soft p-2 text-sm text-warn">
          {data.disclaimer && t("disclaimer")}
        </p>
        <FormError error={downloadError} />
      </Card>

      <section aria-labelledby="schemes-title" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="schemes-title" className="text-xl font-semibold">
            {t("results.schemes")}
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search
                aria-hidden="true"
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t("results.searchPlaceholder")}
                aria-label={t("results.searchPlaceholder")}
                className="w-64 pl-9"
              />
            </div>
            {portals.length > 1 && (
              <select
                aria-label={t("results.allPortals")}
                value={portal}
                onChange={(e) => setPortal(e.target.value)}
                className="min-h-11 rounded-md border border-border bg-background px-3 text-sm"
              >
                <option value="all">{t("results.allPortals")}</option>
                {portals.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-2" role="group" aria-label={t("results.schemes")}>
          {(
            [
              ["all", t("results.filterAll", { count: listed.length })],
              ["eligible_auto", t("results.filterEligible", { count: bucketCount("eligible_auto") })],
              ["eligible_manual", t("results.filterManual", { count: bucketCount("eligible_manual") })],
              ["need_info", t("results.filterNeedInfo", { count: bucketCount("need_info") })],
              ["not_eligible", t("results.filterNotEligible", { count: bucketCount("not_eligible") })],
            ] as const
          ).map(([key, label]) => (
            <Button
              key={key}
              variant={bucket === key ? "default" : "outline"}
              onClick={() => setBucket(key)}
            >
              {label}
            </Button>
          ))}
        </div>

        {otherLevel.size > 0 && (
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            <input type="checkbox" className="h-4 w-4" checked={showOther} onChange={(e) => setShowOther(e.target.checked)} />
            {t("results.showOtherLevel", { count: otherLevel.size })}
          </label>
        )}
        {filtered.length === 0 && <p className="text-muted-foreground">{t("results.noSchemes")}</p>}
        {filtered.map((r) => (
          <SchemeCard
            key={r.scheme_id}
            result={r}
            prepStatus={prepByScheme.get(r.scheme_id)}
            review={data.rules_review?.[r.scheme_id]}
          />
        ))}
      </section>

      <div id="action-tools" className="space-y-6 pt-2">
        <Roadmap items={data.roadmap} />
        <QuestionsCard
          key={JSON.stringify(data.answers)}
          questions={data.questions}
          answers={data.answers}
        />
        <WhatIfPanel results={data.results} hasValidity={hasValidity} />
      </div>
    </div>
  );
}
