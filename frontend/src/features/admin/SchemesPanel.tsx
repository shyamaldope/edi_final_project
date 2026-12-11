/**
 * Published schemes and their version history (staff). A rollback re-publishes an
 * older version as a NEW version (history is never rewritten) and is audited.
 * Values still marked TODO_VERIFY_FROM_GR are listed: such versions cannot be published.
 */
import { ChevronDown, ChevronRight, ExternalLink, History, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { schemeName } from "@/features/results/api";

import { useDeleteScheme, useRollback, useSchemes, useTodos, useVersions } from "./api";

function Versions({ schemeId, current }: { schemeId: string; current: number }) {
  const { t, i18n } = useTranslation();
  const versions = useVersions(schemeId);
  const rollback = useRollback(schemeId);
  if (versions.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (versions.error || !versions.data) return <FormError error={versions.error} />;
  return (
    <div className="space-y-2">
      <table className="data-table">
        <thead>
          <tr>
            <th>{t("adminSchemes.version")}</th>
            <th>{t("adminSchemes.status")}</th>
            <th>{t("adminSchemes.published")}</th>
            <th>{t("adminSchemes.notes")}</th>
            <th>
              <span className="sr-only">{t("adminSchemes.actions")}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {versions.data.map((v) => (
            <tr key={v.version}>
              <td>v{v.version}</td>
              <td>{v.status}</td>
              <td>{v.published_at ? new Date(v.published_at).toLocaleString(i18n.language) : "–"}</td>
              <td>{v.notes ?? "–"}</td>
              <td className="text-right">
                {v.version !== current && v.published_at && (
                  <Button
                    variant="outline"
                    className="min-h-9 text-sm"
                    disabled={rollback.isPending}
                    onClick={() => {
                      if (window.confirm(t("adminSchemes.rollbackConfirm", { version: v.version }))) rollback.mutate(v.version);
                    }}
                  >
                    <History aria-hidden="true" className="h-4 w-4" />
                    {t("adminSchemes.rollback")}
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <FormError error={rollback.error} />
      {rollback.data && (
        <p role="status" className="text-sm text-ok">
          {t("adminSchemes.rolledBack", { version: rollback.data.version })}
        </p>
      )}
    </div>
  );
}

export function SchemesPanel() {
  const { t, i18n } = useTranslation();
  const schemes = useSchemes();
  const remove = useDeleteScheme();
  const todos = useTodos();
  const [open, setOpen] = useState<string | null>(null);

  return (
    <div className="space-y-6">
      <Card className="p-0">
        <div className="border-b border-border p-4">
          <h2 className="text-lg font-semibold">{t("adminSchemes.title", { count: schemes.data?.length ?? 0 })}</h2>
          <p className="text-sm text-muted-foreground">{t("adminSchemes.intro")}</p>
        </div>
        {schemes.isLoading && <p className="p-4" aria-busy="true">{t("common.loading")}</p>}
        <FormError error={schemes.error ?? remove.error} />
        <ul className="divide-y divide-border">
          {(schemes.data ?? []).map((s) => (
            <li key={s.scheme_id}>
              <div className="flex flex-wrap items-center gap-3 p-4 hover:bg-muted">
                <button
                  type="button"
                  aria-expanded={open === s.scheme_id}
                  onClick={() => setOpen(open === s.scheme_id ? null : s.scheme_id)}
                  className="flex min-w-0 flex-1 flex-wrap items-center gap-3 text-left"
                >
                  {open === s.scheme_id ? (
                    <ChevronDown aria-hidden="true" className="h-4 w-4 shrink-0" />
                  ) : (
                    <ChevronRight aria-hidden="true" className="h-4 w-4 shrink-0" />
                  )}
                  <span className="font-medium">{schemeName(s.name, i18n.language)}</span>
                  <span className="rounded-full bg-ok-soft px-2 py-0.5 text-xs font-semibold text-ok">
                    {t("adminSchemes.publishedV", { version: s.version })}
                  </span>
                  {s.synthetic && (
                    <span className="rounded-full bg-accent-soft px-2 py-0.5 text-xs font-semibold">{t("adminSchemes.synthetic")}</span>
                  )}
                  <span className="ml-auto text-sm text-muted-foreground">
                    {s.benefit.amount_verified && typeof s.benefit.amount === "number"
                      ? `₹${s.benefit.amount.toLocaleString("en-IN")}`
                      : t("adminSchemes.amountUnverified")}
                  </span>
                </button>
                <Button
                  type="button"
                  variant="ghost"
                  disabled={remove.isPending}
                  aria-label={`Remove scheme ${schemeName(s.name, i18n.language)}`}
                  data-testid={`remove-scheme-${s.scheme_id}`}
                  className="min-h-8 px-2 text-xs text-fail hover:bg-fail-soft hover:text-fail"
                  onClick={() => {
                    const label = schemeName(s.name, i18n.language);
                    if (window.confirm(`Remove scheme "${label}" (${s.scheme_id})? This will remove all its versions from the Rule Engine.`)) {
                      remove.mutate(s.scheme_id);
                    }
                  }}
                >
                  <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
                  Remove
                </Button>
              </div>
              {open === s.scheme_id && (
                <div className="space-y-3 bg-background px-4 pb-4">
                  {s.official_link && (
                    <a href={s.official_link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-primary underline">
                      {t("adminSchemes.officialLink")} <ExternalLink aria-hidden="true" className="h-3 w-3" />
                    </a>
                  )}
                  <Versions schemeId={s.scheme_id} current={s.version} />
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <h2 className="text-lg font-semibold">{t("adminSchemes.todoTitle")}</h2>
        <p className="mb-3 text-sm text-muted-foreground">{t("adminSchemes.todoIntro")}</p>
        <FormError error={todos.error} />
        {todos.data && todos.data.length === 0 && <p>{t("adminSchemes.todoNone")}</p>}
        <ul className="space-y-2">
          {(todos.data ?? []).map((r) => (
            <li key={r.scheme_id} className="rounded-lg border border-border p-3">
              <p className="font-medium">
                {r.scheme_id} · v{r.version} · {r.status}
              </p>
              <p className="break-all font-mono text-xs text-muted-foreground">{r.todo_paths.join(", ")}</p>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
