/**
 * "Rules reviewed by <name> on <date>" or "Rules not yet reviewed by a person".
 *
 * Journey v2 section 3: every result and report says honestly whether a person has checked
 * the scheme's rules against the official source. Sign-offs come from
 * backend/data/scheme_signoff.yaml; nothing else can turn this label on.
 */
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { useTranslation } from "react-i18next";

export interface RulesReview {
  reviewed_by: string | null;
  reviewed_on: string | null;
}

export function RulesReviewLabel({ review }: { review?: RulesReview | null }) {
  const { t } = useTranslation();
  const reviewed = Boolean(review?.reviewed_by && review.reviewed_on);
  const Icon = reviewed ? ShieldCheck : ShieldAlert;
  return (
    <p className="flex items-center gap-1.5 text-xs text-muted-foreground" data-testid="rules-review">
      <Icon aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
      {reviewed
        ? t("results.rulesReviewed", { name: review?.reviewed_by, date: review?.reviewed_on })
        : t("results.rulesNotReviewed")}
    </p>
  );
}
