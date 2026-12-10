/** Sidebar links per role. Each link points at an area the backend also allows
 * for that role (see AREA_ROLES in App.tsx and backend/app/api/areas.py). */
import {
  Bot,
  ClipboardList,
  ClipboardCheck,
  FileStack,
  GraduationCap,
  LayoutDashboard,
  Library,
  ListChecks,
  type LucideIcon,
  Settings,
  Store,
  UserRound,
} from "lucide-react";

import type { Role } from "@/api/client";

export interface NavItem {
  to: string;
  key: string; // i18n key
  icon: LucideIcon;
  end?: boolean;
}

const STUDENT: NavItem[] = [
  { to: "/student", key: "nav.documents", icon: FileStack, end: true },
  { to: "/student/profile", key: "nav.profile", icon: UserRound },
  { to: "/student/results", key: "nav.results", icon: ListChecks },
  { to: "/student/schemes", key: "nav.schemes", icon: Library },
  { to: "/student/applications", key: "nav.applications", icon: ClipboardList },
  { to: "/student/assistant", key: "nav.assistant", icon: Bot },
];
const INSTITUTE: NavItem = { to: "/institute", key: "nav.institute", icon: GraduationCap };
const OPERATOR: NavItem = { to: "/operator", key: "nav.operator", icon: Store };
// Scheme rule review is part of the Admin workspace.
const REVIEW: NavItem = { to: "/admin/review", key: "nav.reviewer", icon: ClipboardCheck };
const ADMIN: NavItem = { to: "/admin", key: "nav.admin", icon: Settings, end: true };

export const NAV_BY_ROLE: Record<Role, NavItem[]> = {
  student: STUDENT,
  institute_admin: [INSTITUTE],
  operator: [OPERATOR],
  reviewer: [], // retired role: the API refuses these logins
  // The super admin may open every staff area (same rule as the API).
  super_admin: [
    { ...ADMIN, icon: LayoutDashboard },
    REVIEW,
    INSTITUTE,
    OPERATOR,
  ],
};
