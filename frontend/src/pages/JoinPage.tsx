/**
 * /join/:token: a student opens the invite link from their college (SPEC F14).
 * Joining does NOT share anything; sharing needs the separate "share_institute"
 * consent, which the student can give or refuse on the consent screen.
 */
import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { Card, CardTitle } from "@/components/ui/card";
import { useJoin } from "@/features/institute/api";

export function JoinPage() {
  const { t } = useTranslation();
  const { token = "" } = useParams();
  const join = useJoin();
  const { mutate } = join;

  useEffect(() => {
    if (token) mutate(token);
  }, [token, mutate]);

  return (
    <Card className="space-y-3">
      <CardTitle pageTitle>{t("join.title")}</CardTitle>
      {join.isPending && <p aria-busy="true">{t("common.loading")}</p>}
      {join.error && <FormError error={join.error} />}
      {join.isError && <p>{t("join.invalid")}</p>}
      {join.data && (
        <div role="status" className="space-y-2">
          <p className="font-medium">
            {t("join.joined", { name: join.data.name })}
          </p>
          <p>{join.data.sharing ? t("join.sharing") : t("join.notSharing")}</p>
        </div>
      )}
      <Link
        to="/student"
        className="inline-flex min-h-11 items-center font-medium underline"
      >
        {t("join.toDocuments")}
      </Link>
    </Card>
  );
}
