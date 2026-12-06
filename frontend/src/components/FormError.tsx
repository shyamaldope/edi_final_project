import { XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";

import { ApiError } from "@/api/client";

/** Shows an API error as translated text (with an icon, not colour alone). */
export function FormError({ error }: { error: unknown }) {
  const { t } = useTranslation();
  if (!error) return null;
  const code = error instanceof ApiError ? error.code : "generic";
  return (
    <p role="alert" className="flex items-center gap-2 rounded-md bg-fail-soft p-3 text-fail">
      <XCircle aria-hidden="true" className="h-5 w-5 shrink-0" />
      {t(`errors.${code}`)}
    </p>
  );
}
