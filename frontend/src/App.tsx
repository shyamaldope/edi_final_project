import { useTranslation } from "react-i18next";
import { Navigate, Route, Routes } from "react-router-dom";

import type { Role } from "@/api/client";
import { Layout } from "@/components/Layout";
import { useSession } from "@/features/auth/hooks";
import { ProtectedRoute } from "@/features/auth/ProtectedRoute";
import { type Area, homePath } from "@/features/auth/roles";
import { AdminPage } from "@/pages/AdminPage";
import { InstitutePage } from "@/pages/InstitutePage";
import { JoinPage } from "@/pages/JoinPage";
import { OperatorPage } from "@/pages/OperatorPage";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { ReviewQueuePage } from "@/pages/ReviewQueuePage";
import { ReviewTaskPage } from "@/pages/ReviewTaskPage";
import { StudentDocumentsPage } from "@/pages/StudentDocumentsPage";
import { StudentAssistantPage } from "@/pages/StudentAssistantPage";
import { StudentResultsPage } from "@/pages/StudentResultsPage";

/** Which roles may open each area. Must match backend/app/api/areas.py. */
const AREA_ROLES: Record<Area, Role[]> = {
  student: ["student"],
  institute: ["institute_admin", "super_admin"],
  operator: ["operator", "super_admin"],
  reviewer: ["reviewer", "super_admin"],
  admin: ["super_admin"],
};

/** "/" sends a logged-in user to their own area, everyone else to login. */
function RootRedirect() {
  const { t } = useTranslation();
  const { data: user, isLoading } = useSession();
  if (isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  return <Navigate to={user ? homePath(user.role) : "/login"} replace />;
}

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<RootRedirect />} />
        <Route path="login" element={<LoginPage />} />
        <Route path="register" element={<RegisterPage />} />
        {(Object.keys(AREA_ROLES) as Area[]).map((area) => (
          <Route
            key={area}
            path={area}
            element={
              <ProtectedRoute roles={AREA_ROLES[area]}>
                {area === "reviewer" ? (
                  <ReviewQueuePage />
                ) : area === "student" ? (
                  <StudentDocumentsPage />
                ) : area === "institute" ? (
                  <InstitutePage />
                ) : area === "operator" ? (
                  <OperatorPage />
                ) : (
                  <AdminPage />
                )}
              </ProtectedRoute>
            }
          />
        ))}
        <Route
          path="student/results"
          element={
            <ProtectedRoute roles={AREA_ROLES.student}>
              <StudentResultsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="student/assistant"
          element={
            <ProtectedRoute roles={AREA_ROLES.student}>
              <StudentAssistantPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="join/:token"
          element={
            <ProtectedRoute roles={AREA_ROLES.student}>
              <JoinPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="reviewer/tasks/:taskId"
          element={
            <ProtectedRoute roles={AREA_ROLES.reviewer}>
              <ReviewTaskPage />
            </ProtectedRoute>
          }
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
