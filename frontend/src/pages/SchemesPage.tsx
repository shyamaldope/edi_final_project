/**
 * Student scheme browser: every PUBLISHED, source-verified scheme (GET /api/schemes) with
 * the student's own rule-engine status next to it (GET /api/results).
 * Search; filter by status, state/central and course level; save (on this device);
 * compare up to 3 side by side. Below: real schemes found on official portals whose
 * rules are NOT verified yet (GET /api/schemes-pending) - listed with their official
 * link only, never with an eligibility result.
 */
import {
  ArrowRight,
  BadgeCheck,
  ExternalLink,
  Search,
  Star,
} from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { SchemeSummary } from "@/features/admin/api";
import {
  type EligibilityStatus,
  schemeName,
  useResults,
} from "@/features/results/api";
import {
  readSaved,
  usePendingSchemes,
  usePublishedSchemes,
  verifiedAmount,
  writeSaved,
} from "@/features/schemes/api";
import { STATUS_STYLE } from "@/features/schemes/status";
import { cn } from "@/lib/utils";

const LEVELS = ["state", "central", "centrally_sponsored"] as const;
const EDUCATION = [
  "pre_matric",
  "ssc",
  "hsc",
  "iti",
  "diploma",
  "ug",
  "pg",
  "phd",
] as const;
const SELECT = "min-h-11 rounded-md border border-border bg-card px-2";

export function SchemesPage() {
  const { t, i18n } = useTranslation();
  const schemes = usePublishedSchemes();
  const pending = usePendingSchemes();
  const results = useResults();
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<EligibilityStatus | "all">("all");
  const [level, setLevel] = useState<string>("all");
  const [education, setEducation] = useState<string>("all");
  const [savedOnly, setSavedOnly] = useState(false);
  const [saved, setSaved] = useState<string[]>(readSaved);
  const [compare, setCompare] = useState<string[]>([]);

  const statusOf = useMemo(
    () =>
      Object.fromEntries(
        (results.data?.results ?? []).map((r) => [r.scheme_id, r.status]),
      ) as Record<string, EligibilityStatus>,
    [results.data],
  );
  const q = query.trim().toLowerCase();
  const matchesText = (s: SchemeSummary) =>
    !q ||
    schemeName(s.name, i18n.language).toLowerCase().includes(q) ||
    s.name.en.toLowerCase().includes(q) ||
    (s.department ?? "").toLowerCase().includes(q);
  const shown = (schemes.data ?? []).filter(
    (s) =>
      (status === "all" || statusOf[s.scheme_id] === status) &&
      (level === "all" || s.catalogue?.level === level) &&
      (education === "all" ||
        (s.catalogue?.education_levels ?? []).includes(education)) &&
      (!savedOnly || saved.includes(s.scheme_id)) &&
      matchesText(s),
  );
  const pendingShown = (pending.data ?? []).filter(
    (p) =>
      (level === "all" || p.level === level) &&
      (!q ||
        p.name.toLowerCase().includes(q) ||
        (p.department ?? "").toLowerCase().includes(q)),
  );

  function toggleSaved(id: string) {
    const next = saved.includes(id)
      ? saved.filter((x) => x !== id)
      : [...saved, id];
    setSaved(next);
    writeSaved(next);
  }
  function toggleCompare(id: string) {
    setCompare((c) =>
      c.includes(id)
        ? c.filter((x) => x !== id)
        : c.length < 3
          ? [...c, id]
          : c,
    );
  }
  const comparing = (schemes.data ?? []).filter((s) =>
    compare.includes(s.scheme_id),
  );

  return (
    <div>
      <PageHeader
        eyebrow={t("schemes.eyebrow")}
        title={t("schemes.title")}
        description={t("schemes.intro")}
      />
      <div className="mb-4 flex flex-wrap gap-3">
        <label className="relative min-w-64 flex-1">
          <span className="sr-only">{t("schemes.search")}</span>
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-muted-foreground"
          />
          <Input
            className="pl-9"
            placeholder={t("schemes.search")}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <select
          aria-label={t("schemes.statusFilter")}
          className={SELECT}
          value={status}
          onChange={(e) =>
            setStatus(e.target.value as EligibilityStatus | "all")
          }
        >
          <option value="all">{t("schemes.allStatuses")}</option>
          {(Object.keys(STATUS_STYLE) as EligibilityStatus[]).map((s) => (
            <option key={s} value={s}>
              {t(`results.status.${s}`)}
            </option>
          ))}
        </select>
        <select
          aria-label={t("schemesX.levelFilter")}
          className={SELECT}
          value={level}
          onChange={(e) => setLevel(e.target.value)}
        >
          <option value="all">{t("schemesX.allLevels")}</option>
          {LEVELS.map((l) => (
            <option key={l} value={l}>
              {t(`schemesX.level.${l}`)}
            </option>
          ))}
        </select>
        <select
          aria-label={t("schemesX.educationFilter")}
          className={SELECT}
          value={education}
          onChange={(e) => setEducation(e.target.value)}
        >
          <option value="all">{t("schemesX.allEducation")}</option>
          {EDUCATION.map((l) => (
            <option key={l} value={l}>
              {t(`values.course_level.${l}`, l)}
            </option>
          ))}
        </select>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="h-5 w-5"
            checked={savedOnly}
            onChange={(e) => setSavedOnly(e.target.checked)}
          />
          {t("schemesX.savedOnly")}
        </label>
      </div>

      {compare.length > 0 && (
        <Card className="mb-4 space-y-3" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">
              {t("schemesX.compareTitle")}
            </h2>
            <Button
              type="button"
              variant="outline"
              onClick={() => setCompare([])}
            >
              {t("schemesX.compareClear")}
            </Button>
          </div>
          {compare.length >= 3 && (
            <p className="text-sm text-muted-foreground">
              {t("schemesX.compareMax")}
            </p>
          )}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[36rem] text-left text-sm">
              <thead>
                <tr>
                  <th scope="col" className="w-40" />
                  {comparing.map((s) => (
                    <th
                      key={s.scheme_id}
                      scope="col"
                      className="p-2 align-top font-semibold"
                    >
                      {schemeName(s.name, i18n.language)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[
                  [
                    t("schemesX.department"),
                    (s: SchemeSummary) => s.department ?? "–",
                  ],
                  [
                    t("schemesX.levelFilter"),
                    (s: SchemeSummary) =>
                      s.catalogue
                        ? t(`schemesX.level.${s.catalogue.level}`)
                        : "–",
                  ],
                  [
                    t("schemes.yourStatus"),
                    (s: SchemeSummary) =>
                      statusOf[s.scheme_id]
                        ? t(`results.status.${statusOf[s.scheme_id]}`)
                        : t("schemes.noStatus"),
                  ],
                  [
                    t("schemes.benefit"),
                    (s: SchemeSummary) => {
                      const a = verifiedAmount(s.benefit);
                      return a !== null
                        ? `₹${a.toLocaleString("en-IN")}`
                        : t("adminSchemes.amountUnverified");
                    },
                  ],
                  [
                    t("schemesX.educationFilter"),
                    (s: SchemeSummary) =>
                      (s.catalogue?.education_levels ?? [])
                        .map((l) => t(`values.course_level.${l}`, l))
                        .join(", ") || "–",
                  ],
                  [
                    t("schemes.documents"),
                    (s: SchemeSummary) =>
                      (s.document_types ?? [])
                        .map((d) => t(`docTypes.${d}`, d))
                        .join(", ") || "–",
                  ],
                  [
                    t("schemesX.lastVerified"),
                    (s: SchemeSummary) => s.verification?.last_verified ?? "–",
                  ],
                ].map(([label, get]) => (
                  <tr key={label as string} className="border-t border-border">
                    <th
                      scope="row"
                      className="p-2 align-top font-medium text-muted-foreground"
                    >
                      {label as string}
                    </th>
                    {comparing.map((s) => (
                      <td key={s.scheme_id} className="p-2 align-top">
                        {(get as (s: SchemeSummary) => string)(s)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {schemes.isLoading && <p aria-busy="true">{t("common.loading")}</p>}
      <FormError error={schemes.error} />
      {schemes.data && shown.length === 0 && (
        <Card className="text-muted-foreground">{t("schemes.none")}</Card>
      )}
      <ul className="grid gap-4 md:grid-cols-2">
        {shown.map((s) => {
          const mine = statusOf[s.scheme_id];
          const amount = verifiedAmount(s.benefit);
          const isSaved = saved.includes(s.scheme_id);
          const inCompare = compare.includes(s.scheme_id);
          return (
            <li
              key={s.scheme_id}
              className="flex h-full flex-col rounded-xl border border-border bg-card p-5 shadow-[0_1px_2px_rgba(16,24,40,0.05)]"
            >
              <div className="flex flex-wrap items-start gap-2">
                <h2 className="mr-auto font-semibold">
                  <Link
                    to={`/student/schemes/${s.scheme_id}`}
                    className="hover:text-primary hover:underline"
                  >
                    {schemeName(s.name, i18n.language)}
                  </Link>
                </h2>
                {s.synthetic && (
                  <span className="rounded-full bg-accent-soft px-2 py-0.5 text-xs font-semibold">
                    {t("adminSchemes.synthetic")}
                  </span>
                )}
                <button
                  type="button"
                  aria-pressed={isSaved}
                  aria-label={`${isSaved ? t("schemesX.saved") : t("schemesX.save")}: ${schemeName(s.name, i18n.language)}`}
                  title={t("schemesX.savedHint")}
                  onClick={() => toggleSaved(s.scheme_id)}
                  className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md hover:bg-muted"
                >
                  <Star
                    aria-hidden="true"
                    className={cn(
                      "h-5 w-5",
                      isSaved
                        ? "fill-accent text-accent"
                        : "text-muted-foreground",
                    )}
                  />
                </button>
              </div>
              <p className="mt-1 text-sm text-muted-foreground">
                {[
                  s.department,
                  s.catalogue ? t(`schemesX.level.${s.catalogue.level}`) : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              <p className="mt-2 text-sm text-muted-foreground">
                {amount !== null
                  ? t("schemes.amount", {
                      amount: `₹${amount.toLocaleString("en-IN")}`,
                    })
                  : t("adminSchemes.amountUnverified")}
              </p>
              {s.verification?.status === "verified" &&
                s.verification.last_verified && (
                  <p className="mt-1 inline-flex items-center gap-1 text-xs text-ok">
                    <BadgeCheck aria-hidden="true" className="h-4 w-4" />
                    {t("schemesX.verified", {
                      date: s.verification.last_verified,
                    })}{" "}
                    ·{" "}
                    {t(
                      `schemesX.sourceKind.${s.verification.source_kind ?? "gr"}`,
                    )}
                  </p>
                )}
              <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-4">
                {mine ? (
                  <span
                    className={cn(
                      "rounded-full border px-2 py-0.5 text-xs font-semibold",
                      STATUS_STYLE[mine],
                    )}
                  >
                    {t("schemes.yourStatus")}: {t(`results.status.${mine}`)}
                  </span>
                ) : (
                  <span className="text-xs text-muted-foreground">
                    {results.isLoading
                      ? t("common.loading")
                      : t("schemes.noStatus")}
                  </span>
                )}
                <span className="flex items-center gap-3">
                  <label className="flex min-h-11 items-center gap-1 text-sm">
                    <input
                      type="checkbox"
                      className="h-4 w-4"
                      checked={inCompare}
                      disabled={!inCompare && compare.length >= 3}
                      onChange={() => toggleCompare(s.scheme_id)}
                    />
                    {t("schemesX.compare")}
                  </label>
                  <Link
                    to={`/student/schemes/${s.scheme_id}`}
                    className="inline-flex min-h-11 items-center gap-1 text-sm font-medium text-primary"
                  >
                    {t("schemes.details")}{" "}
                    <ArrowRight aria-hidden="true" className="h-4 w-4" />
                  </Link>
                </span>
              </div>
            </li>
          );
        })}
      </ul>

      {pendingShown.length > 0 && !savedOnly && status === "all" && (
        <details className="mt-8 rounded-xl border border-border bg-card p-5">
          <summary className="min-h-11 cursor-pointer font-semibold">
            {t("schemesX.pendingTitle", { count: pendingShown.length })}
          </summary>
          <p className="mt-2 text-sm text-muted-foreground">
            {t("schemesX.pendingIntro")}
          </p>
          <ul className="mt-4 divide-y divide-border">
            {pendingShown.map((p) => (
              <li
                key={p.key}
                className="flex flex-wrap items-center justify-between gap-2 py-3"
              >
                <span>
                  <span className="font-medium">{p.name}</span>
                  <span className="block text-xs text-muted-foreground">
                    {[
                      p.department,
                      p.portal,
                      p.level ? t(`schemesX.level.${p.level}`) : null,
                      p.window,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </span>
                <a
                  href={p.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex min-h-11 items-center gap-1 text-sm text-primary underline"
                >
                  {t("schemesX.openOfficial")}{" "}
                  <ExternalLink aria-hidden="true" className="h-4 w-4" />
                </a>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
