/**
 * Student area, step 3 (SPEC F6-F9, F13): results per scheme with the decision
 * trace, the fix-it roadmap, typed answers for missing values, the what-if
 * simulator, the benefit summary and the downloads (PDF report, upload pack).
 */
import { Download } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { StudentNav } from "@/components/StudentNav";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { download, useResults } from "@/features/results/api";
import { QuestionsCard } from "@/features/results/QuestionsCard";
import { Roadmap } from "@/features/results/Roadmap";
import { SchemeCard } from "@/features/results/SchemeCard";
import { WhatIfPanel } from "@/features/results/WhatIfPanel";

export function StudentResultsPage() {
  const { t, i18n } = useTranslation();
  const results = useResults();
  const [downloadError, setDownloadError] = useState<unknown>(null);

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
  const count = (status: string) => data.results.filter((r) => r.status === status).length;
  const hasValidity = data.consistency.profile.values.has_caste_validity !== undefined ||
    data.results.some((r) => r.document_checks.some((c) => c.type === "caste_validity_certificate" && c.status === "ok"));

  const get = (path: string, name: string) => {
    setDownloadError(null);
    download(path, name).catch(setDownloadError);
  };

  return (
    <div className="space-y-6">
      <StudentNav />
      <Card className="space-y-3">
        <CardTitle>{t("results.title")}</CardTitle>
        <p data-testid="summary">
          {t("results.summary", {
            ready: count("ELIGIBLE"),
            issues: count("ELIGIBLE_BUT_DOCUMENT_ISSUES"),
            unknown: count("CANNOT_DECIDE"),
            total: data.results.length,
          })}
        </p>
        <p className="text-lg font-semibold" data-testid="benefit-total">
          {t("results.benefitTotal", { amount: `₹${data.benefit.total_verified.toLocaleString("en-IN")}` })}
        </p>
        {data.benefit.schemes_without_verified_amount.length > 0 && (
          <p className="text-sm text-muted-foreground">
            {t("results.benefitMissing", { count: data.benefit.schemes_without_verified_amount.length })}
          </p>
        )}
        <p className="rounded-md bg-warn-soft p-2 text-warn">{data.disclaimer && t("disclaimer")}</p>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => get(`/api/results/report.pdf?lang=${i18n.language}`, "readiness-report.pdf")}>
            <Download aria-hidden="true" className="h-4 w-4" />
            {t("results.downloadReport")}
          </Button>
          <Button variant="outline" onClick={() => get("/api/results/upload-pack.zip", "upload-pack.zip")}>
            <Download aria-hidden="true" className="h-4 w-4" />
            {t("results.downloadPack")}
          </Button>
        </div>
        <FormError error={downloadError} />
      </Card>

      <Roadmap items={data.roadmap} />
      <QuestionsCard key={JSON.stringify(data.answers)} questions={data.questions} answers={data.answers} />

      <section aria-labelledby="schemes-title" className="space-y-4">
        <h2 id="schemes-title" className="text-xl font-semibold">
          {t("results.schemes")}
        </h2>
        {data.results.length === 0 && <p>{t("results.noSchemes")}</p>}
        {data.results.map((r) => (
          <SchemeCard key={r.scheme_id} result={r} />
        ))}
      </section>

      <WhatIfPanel results={data.results} hasValidity={hasValidity} />
    </div>
  );
}
