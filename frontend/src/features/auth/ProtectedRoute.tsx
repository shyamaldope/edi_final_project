/**
 * Shows its children only to logged-in users with an allowed role.
 * Not logged in -> /login.  Wrong role -> that user's own home page.
 * (The API checks roles too; this is only for a sensible UI.)
 */
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";

import type { Role } from "@/api/client";

import { useSession } from "./hooks";
import { homePath } from "./roles";

export function ProtectedRoute({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { t } = useTranslation();
  const { data: user, isLoading } = useSession();

  if (isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (!user) return <Navigate to="/login" replace />;
  if (!roles.includes(user.role)) return <Navigate to={homePath(user.role)} replace />;
  return <>{children}</>;
}
