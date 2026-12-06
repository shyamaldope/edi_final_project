/**
 * Status shown everywhere in the app: green = OK, amber = check, red = problem (SPEC §8).
 * Always icon + text, never colour alone, so it works for colour-blind users.
 */
import { AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";

import { cn } from "@/lib/utils";

export type Status = "ok" | "warn" | "fail";

const STYLES: Record<Status, { icon: typeof CheckCircle2; className: string }> = {
  ok: { icon: CheckCircle2, className: "bg-ok-soft text-ok border-ok" },
  warn: { icon: AlertTriangle, className: "bg-warn-soft text-warn border-warn" },
  fail: { icon: XCircle, className: "bg-fail-soft text-fail border-fail" },
};

export function StatusBadge({ status, label }: { status: Status; label?: string }) {
  const { t } = useTranslation();
  const { icon: Icon, className } = STYLES[status];
  return (
    <span
      data-status={status}
      className={cn("inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm font-medium", className)}
    >
      <Icon aria-hidden="true" className="h-4 w-4" />
      {label ?? t(`status.${status}`)}
    </span>
  );
}
