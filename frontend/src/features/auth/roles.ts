import type { Role } from "@/api/client";

/** Each role's area. The API path is /api/<area>/home and the page path is /<area>. */
export type Area = "student" | "institute" | "operator" | "admin";

export const HOME_AREA: Record<Role, Area> = {
  student: "student",
  institute_admin: "institute",
  operator: "operator",
  // Retired role: scheme review is part of Admin. The API refuses these logins.
  reviewer: "admin",
  super_admin: "admin",
};

export function homePath(role: Role): string {
  return `/${HOME_AREA[role]}`;
}
