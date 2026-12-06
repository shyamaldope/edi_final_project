/** The mandatory disclaimer (CLAUDE.md rule 9). Rendered in the footer of every page. */
import { Info } from "lucide-react";
import { useTranslation } from "react-i18next";

export function Disclaimer() {
  const { t } = useTranslation();
  return (
    <p role="note" className="flex items-start gap-2 text-sm text-muted-foreground">
      <Info aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
      <span>{t("disclaimer")}</span>
    </p>
  );
}
