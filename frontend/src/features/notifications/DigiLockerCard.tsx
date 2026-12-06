/**
 * "Import from DigiLocker" (SPEC F18). In this project it talks to a MOCK DigiLocker
 * with synthetic documents, and says so. After the consent page the API sends the
 * browser back to /student?digilocker=imported|denied|error, shown here as a message.
 */
import { FileDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

import { useDigiLockerStatus, useStartDigiLocker } from "./api";

export function DigiLockerCard() {
  const { t } = useTranslation();
  const status = useDigiLockerStatus();
  const start = useStartDigiLocker();
  const [params] = useSearchParams();
  const outcome = params.get("digilocker");
  const count = params.get("count") ?? "0";

  if (!status.data?.enabled) return null; // disabled: no button at all

  return (
    <Card className="space-y-3">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <FileDown aria-hidden="true" className="h-5 w-5" />
        {t("digilocker.title")}
      </h2>
      <p className="text-sm text-muted-foreground">{t("digilocker.intro")}</p>
      {status.data.mock && <p className="text-sm font-medium text-warn">{t("digilocker.mockNote")}</p>}
      {outcome === "imported" && (
        <div role="status">
          <StatusBadge status="ok" label={t("digilocker.imported", { count: Number(count) })} />
        </div>
      )}
      {outcome === "denied" && (
        <div role="status">
          <StatusBadge status="warn" label={t("digilocker.denied")} />
        </div>
      )}
      {outcome === "error" && (
        <div role="status">
          <StatusBadge status="fail" label={t("digilocker.error")} />
        </div>
      )}
      <FormError error={start.error} />
      <Button onClick={() => start.mutate()} disabled={start.isPending}>
        {t("digilocker.button")}
      </Button>
    </Card>
  );
}
