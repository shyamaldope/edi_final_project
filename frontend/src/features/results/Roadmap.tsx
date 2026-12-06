/**
 * Fix-it roadmap (SPEC F7): curated steps, most useful first (the fixes that
 * unlock the most schemes / verified money). Marking a step done keeps it visible
 * until the next check no longer finds the problem (re-upload -> automatic re-check).
 */
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";

import { type RoadmapItem, useMarkStep } from "./api";

const NOT_VERIFIED = "TODO_VERIFY_FROM_GR";

function fill(text: string, item: RoadmapItem, t: ReturnType<typeof useTranslation>["t"]): string {
  return text
    .replaceAll("{document}", item.document_type ? t(`docTypes.${item.document_type}`) : "")
    .replaceAll("{field}", item.field ? t(`fields.${item.field}`, item.field) : "");
}

function Step({ item, number }: { item: RoadmapItem; number: number }) {
  const { t, i18n } = useTranslation();
  const mark = useMarkStep();
  const lang = (["en", "mr", "hi"].includes(i18n.language) ? i18n.language : "en") as "en" | "mr" | "hi";
  const text = item.text[lang] ?? item.text.en;
  if (!text) return null;
  return (
    <li className="space-y-2 border-b border-border py-3 last:border-0" data-testid={`step-${item.code}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold">{number}.</span>
        <h3 className="flex-1 font-semibold">{fill(text.title, item, t)}</h3>
        {item.done ? (
          <StatusBadge status="ok" label={t("roadmap.doneWaiting")} />
        ) : (
          <StatusBadge status={item.severity} label={t(`consistency.severity.${item.severity}`)} />
        )}
      </div>
      <p className="text-muted-foreground">{fill(text.why, item, t)}</p>
      <ol className="list-decimal space-y-1 pl-6">
        {text.steps.map((s) => (
          <li key={s}>{fill(s, item, t)}</li>
        ))}
      </ol>
      {item.unlocks.length > 0 && (
        <p className="text-sm font-medium text-ok">
          {t("roadmap.unlocks", { count: item.unlocks.length })}
          {item.unlock_amount > 0 && ` (₹${item.unlock_amount.toLocaleString("en-IN")})`}
        </p>
      )}
      {item.office !== null && (
        <p className="text-sm text-muted-foreground">
          {item.office === NOT_VERIFIED ? t("roadmap.officeNotVerified") : item.office}
          {item.typical_time && item.typical_time !== NOT_VERIFIED && ` · ${item.typical_time}`}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" onClick={() => mark.mutate({ key: item.key, done: !item.done })} disabled={mark.isPending}>
          {item.done ? t("roadmap.markNotDone") : t("roadmap.markDone")}
        </Button>
        {item.code !== "missing_value" && (
          <Link className="inline-flex min-h-11 items-center underline" to="/student">
            {t("roadmap.uploadNew")}
          </Link>
        )}
      </div>
    </li>
  );
}

export function Roadmap({ items }: { items: RoadmapItem[] }) {
  const { t } = useTranslation();
  return (
    <Card>
      <CardTitle>{t("roadmap.title")}</CardTitle>
      <p className="text-muted-foreground">{t("roadmap.intro")}</p>
      {items.length === 0 ? (
        <div className="mt-3">
          <StatusBadge status="ok" label={t("roadmap.nothing")} />
        </div>
      ) : (
        <ol className="mt-2" aria-label={t("roadmap.title")}>
          {items.map((item, i) => (
            <Step key={item.key} item={item} number={i + 1} />
          ))}
        </ol>
      )}
    </Card>
  );
}
