import type { EligibilityStatus } from "@/features/results/api";

/** Colour of each eligibility status (same meaning everywhere). */
export const STATUS_STYLE: Record<EligibilityStatus, string> = {
  ELIGIBLE: "bg-ok-soft text-ok border-ok/40",
  ELIGIBLE_BUT_DOCUMENT_ISSUES: "bg-warn-soft text-warn border-warn/40",
  CANNOT_DECIDE: "bg-primary-soft text-primary border-primary/30",
  NOT_ELIGIBLE: "bg-fail-soft text-fail border-fail/40",
};
