/**
 * Landing page for one role area. Phase 0: a placeholder that proves the role check
 * works end to end (it calls GET /api/<area>/home, which the API protects by role).
 */
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { apiFetch, type Role } from "@/api/client";
import { FormError } from "@/components/FormError";
import { StatusBadge } from "@/components/StatusBadge";
import { Card, CardTitle } from "@/components/ui/card";
import type { Area } from "@/features/auth/roles";

interface AreaHome {
  area: Area;
  role: Role;
  full_name: string;
}

export function HomePage({ area }: { area: Area }) {
  const { t } = useTranslation();
  const { data, isLoading, error } = useQuery({
    queryKey: ["area-home", area],
    queryFn: () => apiFetch<AreaHome>(`/api/${area}/home`),
  });

  if (isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (error || !data) return <FormError error={error} />;

  return (
    <div className="space-y-6">
      <Card>
        <CardTitle pageTitle>
          {t("home.welcome", { name: data.full_name })}
        </CardTitle>
        <p className="text-muted-foreground">
          {t("home.signedInAs", { role: t(`roles.${data.role}`) })}
        </p>
        <p className="mt-4 text-lg">{t(`home.area.${area}`)}</p>
        <p className="mt-2 text-muted-foreground">{t("home.comingSoon")}</p>
      </Card>
      <section aria-labelledby="legend-title">
        <h2 id="legend-title" className="mb-2 font-semibold">
          {t("status.legendTitle")}
        </h2>
        <div className="flex flex-wrap gap-2">
          <StatusBadge status="ok" />
          <StatusBadge status="warn" />
          <StatusBadge status="fail" />
        </div>
      </section>
    </div>
  );
}
