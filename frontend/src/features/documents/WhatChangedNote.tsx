/**
 * "What changed" after the student confirms a document (journey v2, Step 6).
 *
 * The backend re-runs the rule engine before and after the confirmation and sends the
 * difference (app/results/changes.py). This only shows it: which schemes moved, which
 * documents the schemes the student can still get still need, and how many questions are
 * still open. It decides nothing.
 */
import { Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { schemeName } from "@/features/results/api";

import type { WhatChanged } from "./api";

export function WhatChangedNote({ changed }: { changed: WhatChanged }) {
  const { t, i18n } = useTranslation();
  const status = (s: string) => t(`results.status.${s}`, s);
  return (
    <div className="space-y-2 rounded-lg border border-primary/30 bg-primary/5 p-4" role="status" data-testid="what-changed">
      <p className="flex items-center gap-2 font-semibold">
        <Sparkles aria-hidden="true" className="h-4 w-4 text-primary" />
        {t("whatChanged.title")}
      </p>
      {changed.moved.length === 0 ? (
        <p className="text-sm">{t("whatChanged.none")}</p>
      ) : (
        <>
          <p className="text-sm">{t("whatChanged.moved", { count: changed.moved.length })}</p>
          <ul className="list-disc space-y-0.5 pl-5 text-sm">
            {changed.moved.map((m) => (
              <li key={m.scheme_id} data-testid={`moved-${m.scheme_id}`}>
                {t("whatChanged.move", {
                  name: schemeName(m.scheme_name, i18n.language),
                  from: status(m.before),
                  to: status(m.after),
                })}
              </li>
            ))}
          </ul>
        </>
      )}
      {changed.still_needs.map((need) => (
        <p key={need.doc_type} className="text-sm">
          {t("whatChanged.stillNeeds", { count: need.schemes.length, doc: t(`docTypes.${need.doc_type}`, need.doc_type) })}
        </p>
      ))}
      {changed.questions_open > 0 && (
        <p className="text-sm">{t("whatChanged.questions", { count: changed.questions_open })}</p>
      )}
      <Link to="/student/results" className="inline-flex min-h-11 items-center font-medium text-primary hover:underline">
        {t("whatChanged.seeResults")}
      </Link>
    </div>
  );
}
