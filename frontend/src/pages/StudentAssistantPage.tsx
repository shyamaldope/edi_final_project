/**
 * Student area: ask a question. Kept as its own page for old links; the same question
 * mode is also on "About you" (journey v2: the assistant is an "Ask" panel, not a step).
 */
import { useTranslation } from "react-i18next";

import { PageHeader } from "@/components/PageHeader";
import { StudentNav } from "@/components/StudentNav";
import { AskPanel } from "@/features/assistant/AskPanel";

export function StudentAssistantPage() {
  const { t } = useTranslation();
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={t("assistant.eyebrow")} title={t("assistant.pageTitle")} description={t("assistant.pageIntro")} />
      <StudentNav />
      <AskPanel />
    </div>
  );
}
