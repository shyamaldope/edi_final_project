import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { Card } from "@/components/ui/card";
import { type FormField, useProfileForm } from "@/features/applications/api";

function formatFieldValue(f: FormField, t: TFunction): string {
  const v = f.value;
  if (typeof v === "boolean") {
    return t(v ? "common.yes" : "common.no");
  }
  if (f.field === "annual_family_income" && typeof v === "number") {
    return `₹${v.toLocaleString("en-IN")}`;
  }
  if ((f.unit === "percent" || f.field.includes("percentage")) && typeof v === "number") {
    return `${v}%`;
  }
  const str = String(v);
  return t(`values.${f.field}.${str}`, str);
}

export function YourDetailsCard() {
  const { t } = useTranslation();
  const form = useProfileForm();

  if (form.isLoading || !form.data) return null;

  const answered = form.data.sections
    .flatMap((s) => s.fields)
    .filter((f) => f.value !== null && f.value !== undefined && f.value !== "");

  return (
    <Card className="space-y-3" data-testid="your-details-card">
      <div>
        <h2 className="text-lg font-semibold">Your details</h2>
        <p className="text-xs text-muted-foreground">
          Please check these. Your results are worked out from them.
        </p>
      </div>

      {answered.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          No answers saved yet for your account. Tell us about yourself or fill the form.
        </p>
      ) : (
        <dl className="divide-y divide-border text-sm">
          {answered.map((f) => {
            const status = f.source === "document" ? "from_document" : "typed";
            return (
              <div key={f.field} className="flex flex-wrap items-baseline justify-between gap-2 py-1.5">
                <dt className="text-muted-foreground">{t(`fields.${f.field}`, f.field)}</dt>
                <dd className="flex items-baseline gap-2 text-right">
                  <span className="font-semibold">{formatFieldValue(f, t)}</span>
                  <span className="text-xs text-muted-foreground">{t(`valueStatus.${status}`)}</span>
                </dd>
              </div>
            );
          })}
        </dl>
      )}

      <div>
        <Link
          to="/student/profile"
          className="inline-block text-sm font-medium text-primary underline"
          data-testid="change-my-answers"
        >
          Change my answers
        </Link>
      </div>
    </Card>
  );
}
