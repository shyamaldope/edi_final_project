import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { Card, CardTitle } from "@/components/ui/card";

export function NotFoundPage() {
  const { t } = useTranslation();
  return (
    <Card className="mx-auto max-w-md text-center">
      <CardTitle pageTitle>{t("notFound.title")}</CardTitle>
      <Link to="/" className="text-primary underline">
        {t("notFound.back")}
      </Link>
    </Card>
  );
}
