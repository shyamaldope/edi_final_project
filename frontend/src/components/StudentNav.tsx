/** Tabs for the student area: documents -> results -> assistant (SPEC §8 wizard). */
import { useTranslation } from "react-i18next";
import { NavLink } from "react-router-dom";

import { cn } from "@/lib/utils";

const TABS = [
  { to: "/student", key: "studentNav.documents", end: true },
  { to: "/student/results", key: "studentNav.results", end: false },
  { to: "/student/assistant", key: "studentNav.assistant", end: false },
];

export function StudentNav() {
  const { t } = useTranslation();
  return (
    <nav aria-label={t("studentNav.label")} className="mb-6 flex flex-wrap gap-2 border-b border-border pb-2">
      {TABS.map((tab) => (
        <NavLink
          key={tab.to}
          to={tab.to}
          end={tab.end}
          className={({ isActive }) =>
            cn(
              "inline-flex min-h-11 items-center rounded-md px-4 font-medium",
              isActive ? "bg-primary text-primary-foreground" : "hover:bg-muted",
            )
          }
        >
          {t(tab.key)}
        </NavLink>
      ))}
    </nav>
  );
}
