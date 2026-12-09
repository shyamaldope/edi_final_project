/** The student's steps (journey v2): About you -> Your schemes -> Your documents -> Your
 * applications, each a real link with a live status. "Ask" (the assistant) is always
 * available beside them, not a step. The old pages and routes are unchanged. */
import { useTranslation } from "react-i18next";
import { MessageCircleQuestion } from "lucide-react";
import { Link, NavLink } from "react-router-dom";

import { useApplications, useProfileForm } from "@/features/applications/api";
import { useDocuments } from "@/features/documents/api";
import { useResults } from "@/features/results/api";
import { cn } from "@/lib/utils";

const TABS = [
  { to: "/student/about", id: "profile", key: "studentNav.about", hint: "studentNav.aboutHint", end: false },
  { to: "/student/results", id: "results", key: "studentNav.schemes", hint: "studentNav.schemesHint", end: false },
  { to: "/student", id: "documents", key: "studentNav.yourDocuments", hint: "studentNav.documentsHint", end: true },
  { to: "/student/applications", id: "applications", key: "studentNav.applications", hint: "studentNav.applicationsHint", end: false },
] as const;

export function StudentNav() {
  const { t } = useTranslation();
  const profile = useProfileForm();
  const docs = useDocuments(true);
  const results = useResults();
  const applications = useApplications();

  function badgeFor(id: (typeof TABS)[number]["id"]): string | null {
    if (id === "profile" && profile.data && typeof profile.data.percent === "number") {
      return profile.data.percent === 100
        ? t("studentNav.badges.profileDone")
        : t("studentNav.badges.profileToDo"); // no "N/M answered" counter: it confused students
    }
    if (id === "documents" && Array.isArray(docs.data)) {
      const toConfirm = docs.data.filter((d) => d.status === "ready" && !d.confirmed).length;
      const ready = docs.data.filter((d) => d.status === "ready" && d.confirmed).length;
      if (toConfirm > 0) return t("studentNav.badges.docsReview", { count: toConfirm });
      if (ready > 0) return t("studentNav.badges.docsReady", { ready });
      return t("studentNav.badges.docsNone");
    }
    if (id === "results" && results.data && Array.isArray(results.data.results)) {
      const isManual = (s: (typeof results.data.results)[number]) =>
        s.unmapped_conditions.length > 0 || s.unverified_rules.length > 0 || s.status === "ELIGIBLE_BUT_DOCUMENT_ISSUES";
      const eligible = results.data.results.filter(
        (s) => s.status === "ELIGIBLE" && !isManual(s),
      ).length;
      const review = results.data.results.filter(
        (s) => (s.status === "ELIGIBLE" || s.status === "ELIGIBLE_BUT_DOCUMENT_ISSUES") && isManual(s),
      ).length;
      return review > 0
        ? t("studentNav.badges.resultsManual", { eligible, review })
        : t("studentNav.badges.resultsCount", { eligible });
    }
    if (id === "applications" && Array.isArray(applications.data)) {
      return applications.data.length > 0 ? t("studentNav.badges.appsCount", { count: applications.data.length }) : null;
    }
    return null;
  }

  return (
    <nav aria-label={t("studentNav.label")} className="mb-6 space-y-2">
      <div className="flex justify-end">
        <Link
          to="/student/about?mode=ask"
          className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-primary/40 px-3 text-sm font-medium text-primary hover:bg-primary-soft/40"
          data-testid="nav-ask"
        >
          <MessageCircleQuestion aria-hidden="true" className="h-4 w-4" />
          {t("studentNav.ask")}
        </Link>
      </div>
      <ol className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {TABS.map((tab) => {
          const badge = badgeFor(tab.id);
          return (
            <li key={tab.to}>
              <NavLink
                to={tab.to}
                end={tab.end}
                className={({ isActive }) =>
                  cn(
                    "flex min-h-11 flex-col rounded-xl border px-4 py-2 transition-colors",
                    isActive
                      ? "border-primary bg-primary text-primary-foreground shadow-sm"
                      : "border-border bg-card hover:border-primary/50",
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span className="flex items-center justify-between gap-2 font-semibold">
                      <span>{t(tab.key)}</span>
                      {badge && (
                        <span
                          data-testid={`nav-badge-${tab.id}`}
                          className={cn(
                            "rounded-full px-2 py-0.5 text-[11px] font-medium",
                            isActive ? "bg-primary-foreground/20 text-primary-foreground" : "bg-muted text-muted-foreground",
                          )}
                        >
                          {badge}
                        </span>
                      )}
                    </span>
                    <span className={cn("text-xs", isActive ? "text-primary-foreground/80" : "text-muted-foreground")}>
                      {t(tab.hint)}
                    </span>
                  </>
                )}
              </NavLink>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
