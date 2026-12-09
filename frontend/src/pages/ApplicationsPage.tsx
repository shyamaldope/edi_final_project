/**
 * The student's applications: local progress in this app next to the status on the
 * official portal (as reported by the student). The two are never mixed.
 */
import { ArrowRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { Card } from "@/components/ui/card";
import { shortDate, useApplications } from "@/features/applications/api";
import { schemeName } from "@/features/results/api";
import { usePublishedSchemes } from "@/features/schemes/api";

export function ApplicationsPage() {
  const { t, i18n } = useTranslation();
  const apps = useApplications();
  const schemes = usePublishedSchemes();
  const nameOf = (id: string) => {
    const s = schemes.data?.find((x) => x.scheme_id === id);
    return s ? schemeName(s.name, i18n.language) : id;
  };

  return (
    <div>
      <PageHeader
        eyebrow={t("applications.eyebrow")}
        title={t("applications.title")}
        description={t("applications.intro")}
      />
      {apps.isLoading && <p aria-busy="true">{t("common.loading")}</p>}
      <FormError error={apps.error} />
      {apps.data && apps.data.length === 0 && (
        <Card className="text-muted-foreground">{t("applications.none")}</Card>
      )}
      <ul className="grid gap-4 md:grid-cols-2">
        {apps.data?.map((a) => (
          <li key={a.scheme_id}>
            <Link
              to={`/student/apply/${a.scheme_id}`}
              className="flex h-full flex-col gap-3 rounded-xl border border-border bg-card p-5 transition-colors hover:border-primary/60"
            >
              <h2 className="font-semibold">{nameOf(a.scheme_id)}</h2>
              <dl className="grid grid-cols-2 gap-2 text-sm">
                <div>
                  <dt className="text-muted-foreground">
                    {t("applications.local")}
                  </dt>
                  <dd className="font-medium">{t(`apply.stage.${a.stage}`)}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">
                    {t("applications.gov")}
                  </dt>
                  <dd className="font-medium">
                    {t(`apply.govStatus.${a.government_status}`)}
                  </dd>
                </div>
                {a.official_reference && (
                  <div className="col-span-2">
                    <dt className="text-muted-foreground">
                      {t("apply.reference")}
                    </dt>
                    <dd className="font-mono">{a.official_reference}</dd>
                  </div>
                )}
              </dl>
              <span className="mt-auto flex items-center justify-between text-sm">
                <span className="text-muted-foreground">
                  {t("apply.lastUpdate", { date: shortDate(a.updated_at) })}
                </span>
                <span className="inline-flex items-center gap-1 font-medium text-primary">
                  {t("applications.open")}{" "}
                  <ArrowRight aria-hidden="true" className="h-4 w-4" />
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
