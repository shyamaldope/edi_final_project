/**
 * Guidance-only helper for SGPA / CGPA / Percentage questions in the Education section.
 * Strictly informational: never auto-fills or overwrites any profile or eligibility field.
 */
import { Calculator, ChevronDown, ChevronUp } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Input } from "@/components/ui/input";

export function GradeScaleHelper() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [sampleCgpa, setSampleCgpa] = useState("8.20");
  const parsed = Number(sampleCgpa);
  const valid = Number.isFinite(parsed) && parsed >= 0 && parsed <= 10;
  const approxPct = valid ? (parsed * 9.5).toFixed(2) : null;

  return (
    <div className="mb-4 rounded-lg border border-border bg-muted/40 p-3 text-sm" data-testid="grade-scale-helper">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-2 text-left font-medium text-primary"
      >
        <span className="inline-flex items-center gap-2">
          <Calculator aria-hidden="true" className="h-4 w-4" />
          {t("gradeHelper.toggle")}
        </span>
        {open ? <ChevronUp aria-hidden="true" className="h-4 w-4" /> : <ChevronDown aria-hidden="true" className="h-4 w-4" />}
      </button>
      {open && (
        <div className="mt-3 space-y-2 border-t border-border pt-3 text-xs text-muted-foreground">
          <p className="font-semibold text-foreground">{t("gradeHelper.title")}</p>
          <p>{t("gradeHelper.sgpaRule")}</p>
          <p>{t("gradeHelper.noFakeRule")}</p>
          <div className="mt-2 flex flex-wrap items-center gap-3 rounded-md border border-border bg-background p-2.5">
            <label htmlFor="cgpa-preview-input" className="text-xs font-medium text-foreground">
              {t("gradeHelper.previewLabel")}
            </label>
            <Input
              id="cgpa-preview-input"
              type="number"
              step="0.01"
              min={0}
              max={10}
              placeholder={t("gradeHelper.previewInput")}
              className="h-9 w-28"
              value={sampleCgpa}
              onChange={(e) => setSampleCgpa(e.target.value)}
            />
            {approxPct !== null && (
              <span className="text-xs font-medium text-foreground" data-testid="grade-preview-result">
                {t("gradeHelper.previewResult", { pct: approxPct })}
              </span>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
