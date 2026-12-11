/**
 * Journey v2, Step 3: the results in plain words, inside the conversation.
 * Eligible / Eligible, one thing to check yourself / Need more information / Not eligible.
 * It only regroups the rule engine's results (GET /api/intake/summary); the top three
 * possible schemes come first and "See all" opens the results page. Every item says
 * why: the missing answers, or the one rule that failed with its GR quote.
 */
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { Card } from "@/components/ui/card";

import { type SummaryGroup, type SummaryItem, useIntakeSummary } from "./api";

const GROUPS: SummaryGroup[] = ["eligible", "eligible_check", "need_info", "not_eligible"];
const TONE: Record<SummaryGroup, string> = {
  eligible: "text-ok",
  eligible_check: "text-ok",
  need_info: "text-warn",
  not_eligible: "text-fail",
};

function Why({ item }: { item: SummaryItem }) {
  const { t } = useTranslation();
  if (item.group === "need_info" && item.missing.length > 0) {
    return (
      <span>
        {t("summary.needs", { fields: item.missing.map((f) => t(`fields.${f}`, f)).join(", ") })}
      </span>
    );
  }
  if (item.group === "eligible_check") return <span>{t("summary.checkYourself", { count: item.manual_checks })}</span>;
  if (item.group === "not_eligible" && item.failed) {
    return (
      <span>
        {t("summary.failedOn", { field: t(`fields.${item.failed.field}`, item.failed.field) })}
        {item.failed.quote && <span className="block italic text-muted-foreground">“{item.failed.quote}”</span>}
      </span>
    );
  }
  return null;
}

export function PlainSummaryCard() {
  const { t, i18n } = useTranslation();
  const summary = useIntakeSummary();
  const lang = (i18n.resolvedLanguage ?? "en").slice(0, 2);
  if (summary.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (summary.error || !summary.data) return <FormError error={summary.error} />;
  const { counts, top, total_schemes, not_applicable } = summary.data;
  const matchingCount = GROUPS.reduce((acc, g) => acc + (counts[g] ?? 0), 0);
  const totalCount = total_schemes ?? matchingCount + (not_applicable ?? 0);
  const skippedCount = not_applicable ?? 0;
  const name = (item: SummaryItem) => item.scheme_name[lang] ?? item.scheme_name.en ?? item.scheme_id;

  return (
    <Card className="space-y-3" data-testid="plain-summary">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{t("summary.title")}</h2>
        {summary.isFetching && (
          <span className="text-xs text-muted-foreground" aria-live="polite">
            {t("common.loading")}
          </span>
        )}
      </div>
      <ul className="grid gap-2 sm:grid-cols-2">
        {GROUPS.map((g) => (
          <li key={g} className="rounded-md border border-border p-2.5 text-sm" data-testid={`summary-${g}`}>
            <span className={`text-xl font-bold ${TONE[g]}`}>{counts[g]}</span>{" "}
            <span>{t(`summary.groups.${g}`)}</span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground" data-testid="summary-total-breakdown">
        {skippedCount > 0
          ? `${matchingCount} matching your profile + ${skippedCount} for other courses/categories = ${totalCount} total schemes`
          : `Total: ${totalCount} schemes evaluated`}
      </p>
      {top.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold">{t("summary.topTitle")}</h3>
          <ol className="mt-1 space-y-2">
            {top.map((item) => (
              <li key={item.scheme_id} className="rounded-md bg-muted/40 p-2.5 text-sm">
                <Link to={`/student/schemes/${item.scheme_id}`} className="font-medium text-primary underline">
                  {name(item)}
                </Link>{" "}
                <span className={`text-xs font-semibold ${TONE[item.group]}`}>{t(`summary.groups.${item.group}`)}</span>
                <p className="text-xs">
                  <Why item={item} />
                </p>
              </li>
            ))}
          </ol>
        </div>
      )}
      <Link to="/student/results" className="inline-block text-sm font-medium text-primary underline" data-testid="summary-see-all">
        {t("summary.seeAll")}
      </Link>
      <p className="text-xs text-muted-foreground">{t("disclaimer")}</p>
    </Card>
  );
}
