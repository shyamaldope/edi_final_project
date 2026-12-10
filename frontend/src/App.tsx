import { useTranslation } from "react-i18next";
import { Navigate, Route, Routes, useParams } from "react-router-dom";

import type { Role } from "@/api/client";
import { Layout } from "@/components/Layout";
import { useSession } from "@/features/auth/hooks";
import { ProtectedRoute } from "@/features/auth/ProtectedRoute";
import { type Area, homePath } from "@/features/auth/roles";
import { AboutYouPage } from "@/pages/AboutYouPage";
import { AdminPage } from "@/pages/AdminPage";
import { ApplicationsPage } from "@/pages/ApplicationsPage";
import { ApplyPage } from "@/pages/ApplyPage";
import { InstitutePage } from "@/pages/InstitutePage";
import { JoinPage } from "@/pages/JoinPage";
import { LandingPage } from "@/pages/LandingPage";
import { OperatorPage } from "@/pages/OperatorPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { ReviewQueuePage } from "@/pages/ReviewQueuePage";
import { ReviewTaskPage } from "@/pages/ReviewTaskPage";
import { SchemeDetailPage } from "@/pages/SchemeDetailPage";
import { SchemesPage } from "@/pages/SchemesPage";
import { StudentDocumentsPage } from "@/pages/StudentDocumentsPage";
import { StudentAssistantPage } from "@/pages/StudentAssistantPage";
import { StudentResultsPage } from "@/pages/StudentResultsPage";

/** Which roles may open each area. Must match backend/app/api/areas.py. */
const AREA_ROLES: Record<Area, Role[]> = {
  student: ["student"],
  institute: ["institute_admin", "super_admin"],
  operator: ["operator", "super_admin"],
  admin: ["super_admin"],
};

/** Old /reviewer/tasks/:id links: scheme review now lives inside the Admin workspace. */
function LegacyReviewTaskRedirect() {
  const { taskId } = useParams();
  return <Navigate to={`/admin/review/tasks/${taskId ?? ""}`} replace />;
}

/** "/" sends a logged-in user to their own area; everyone else sees the public landing page. */
function RootRedirect() {
  const { t } = useTranslation();
  const { data: user, isLoading } = useSession();
  if (isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  return user ? <Navigate to={homePath(user.role)} replace /> : <LandingPage />;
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
                {area === "student" ? (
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
          path="student/schemes"
          element={
            <ProtectedRoute roles={AREA_ROLES.student}>
              <SchemesPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="student/schemes/:schemeId"
          element={
            <ProtectedRoute roles={AREA_ROLES.student}>
              <SchemeDetailPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="student/profile"
          element={
            <ProtectedRoute roles={AREA_ROLES.student}>
              <ProfilePage />
            </ProtectedRoute>
          }
        />
        <Route
          path="student/applications"
          element={
            <ProtectedRoute roles={AREA_ROLES.student}>
              <ApplicationsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="student/apply/:schemeId"
          element={
            <ProtectedRoute roles={AREA_ROLES.student}>
              <ApplyPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="student/about"
          element={
            <ProtectedRoute roles={AREA_ROLES.student}>
              <AboutYouPage />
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
        <Route path="join/:token" element={<JoinPage />} />
        {/* Scheme rule review is part of the Admin workspace (no separate reviewer login). */}
        <Route
          path="admin/review"
          element={
            <ProtectedRoute roles={AREA_ROLES.admin}>
              <ReviewQueuePage />
            </ProtectedRoute>
          }
        />
        <Route
          path="admin/review/tasks/:taskId"
          element={
            <ProtectedRoute roles={AREA_ROLES.admin}>
              <ReviewTaskPage />
            </ProtectedRoute>
          }
        />
        <Route path="reviewer" element={<Navigate to="/admin/review" replace />} />
        <Route path="reviewer/tasks/:taskId" element={<LegacyReviewTaskRedirect />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
