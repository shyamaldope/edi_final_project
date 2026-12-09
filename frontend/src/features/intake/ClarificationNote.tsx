/**
 * "This does not fit together, please check": shown when what the student said is
 * implausible or ambiguous (see backend app/intake/plausibility.py). Nothing from that
 * sentence is saved until it is clear; the server checks again on save.
 */
import { HelpCircle } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { Clarification } from "./api";

export function ClarificationNote({ items }: { items: Clarification[] }) {
  const { t } = useTranslation();
  if (items.length === 0) return null;
  return (
    <div
      role="alert"
      className="space-y-1 rounded-md border border-warn/50 bg-warn-soft/50 p-3 text-sm"
      data-testid="intake-clarification"
    >
      <p className="flex items-center gap-1.5 font-semibold text-warn">
        <HelpCircle aria-hidden="true" className="h-4 w-4" />
        {t("intake.clarify.title")}
      </p>
      {items.map((c) => (
        <p key={`${c.code}-${c.ask}`} data-testid={`clarify-${c.code}`}>
          {t(`intake.clarify.${c.code}`, { defaultValue: t("intake.clarify.other"), ...c.params })}{" "}
          <span className="font-medium">
            {t("intake.clarify.askNext", { field: t(`fields.${c.ask}`, c.ask) })}
          </span>
        </p>
      ))}
      <p className="text-xs text-muted-foreground">{t("intake.clarify.nothingSaved")}</p>
    </div>
  );
}
