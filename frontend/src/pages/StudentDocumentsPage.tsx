/**
 * Student area, step 2 (after the profile): add documents and check what was read from
 * them. Consent comes first. The personalised document checklist appears once the
 * profile says who the student is (onboarding first); until then a card leads there.
 */
import { Camera, UserRound } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useSearchParams } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { StudentNav } from "@/components/StudentNav";
import { Button, LinkButton } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useProfileForm } from "@/features/applications/api";
import { useDeleteAccount } from "@/features/auth/hooks";
import {
  useConsents,
  useDocAi,
  useDeleteAllDocuments,
  useDocuments,
} from "@/features/documents/api";
import { CertificateValidityHelper } from "@/features/documents/CertificateValidityHelper";
import { ConsentCard } from "@/features/documents/ConsentCard";
import { DocumentChecklist } from "@/features/documents/DocumentChecklist";
import { ConsistencyPanel } from "@/features/documents/ConsistencyPanel";
import { DocumentCard } from "@/features/documents/DocumentCard";
import { UploadCard } from "@/features/documents/UploadCard";
import { DigiLockerCard } from "@/features/notifications/DigiLockerCard";
import { NotificationsCard } from "@/features/notifications/NotificationsCard";
import { download } from "@/features/results/api";
import { ABOUT_SEEN } from "@/pages/AboutYouPage";

function aboutSeen(): boolean {
  try {
    return window.sessionStorage.getItem(ABOUT_SEEN) === "1";
  } catch {
    return true; // storage unavailable: never trap the student in a redirect loop
  }
}

export function StudentDocumentsPage() {
  const { t } = useTranslation();
  const consents = useConsents();
  const checkGranted =
    consents.data?.some((c) => c.purpose === "check" && c.granted) ?? false;
  const documents = useDocuments(checkGranted);
  const form = useProfileForm();
  const deleteAll = useDeleteAllDocuments();
  const docAi = useDocAi();
  const deleteAccount = useDeleteAccount();
  const [editingConsent, setEditingConsent] = useState(false);
  const [params] = useSearchParams();
  const focusDoc = Number(params.get("doc") ?? NaN);
  const focusField = params.get("field")
    ? Number(params.get("field"))
    : undefined;

  if (consents.isLoading || form.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (consents.error || !consents.data)
    return <FormError error={consents.error} />;

  // Journey v2: a brand-new student (no answers, no documents) starts at "Tell us about
  // yourself". Once that page was seen in this browser session, no more redirects.
  if (form.data && form.data.answered === 0 && (documents.data ?? []).length === 0 && !aboutSeen()) {
    return <Navigate to="/student/about" replace />;
  }

  if (!checkGranted || editingConsent) {
    return (
      <ConsentCard
        consents={consents.data}
        onDone={() => setEditingConsent(false)}
      />
    );
  }

  const docs = documents.data ?? [];
  const ready = docs.filter((d) => d.status === "ready" && d.confirmed).length;
  // Onboarding first: the document checklist is personalised by the profile, so it is
  // shown once the two values that decide most schemes (category, course level) are
  // known, from a typed answer or a document.
  const known = new Set(
    (form.data?.sections ?? []).flatMap((s) => s.fields.filter((f) => f.value !== null && f.value !== undefined).map((f) => f.field)),
  );
  // Category counts only when the form asks it (no relevant scheme may use it).
  const asked = new Set((form.data?.sections ?? []).flatMap((s) => s.fields.map((f) => f.field)));
  const onboarded = known.has("course_level") && (known.has("category") || !asked.has("category"));

  return (
    <div>
      <PageHeader
        eyebrow={t("documents.eyebrow")}
        title={t("documents.title")}
        description={t("documents.intro")}
      />
      <StudentNav />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {onboarded ? (
            <>
              <CertificateValidityHelper />
              <div id="checklist" className="scroll-mt-24">
                <DocumentChecklist documents={docs} />
              </div>
            </>
          ) : form.data ? (
            <Card className="space-y-3 border-primary/40 bg-primary-soft">
              <h2 className="flex items-center gap-2 text-xl font-semibold">
                <UserRound aria-hidden="true" className="h-5 w-5 text-primary" />
                {t("onboarding.title")}
              </h2>
              <p>{t("onboarding.body")}</p>
              <LinkButton to="/student/profile">{t("onboarding.start")}</LinkButton>
              <p className="text-sm text-muted-foreground">{t("onboarding.why")}</p>
            </Card>
          ) : null}

          <div id="upload" className="scroll-mt-24 space-y-6">
            {docAi.data?.available && (
              <Card className="space-y-2" data-testid="ai-reader-notice">
                <p className="font-medium">
                  {docAi.data.consented ? t("documents.ai.on") : t("documents.ai.off")}
                </p>
                <p className="text-sm text-muted-foreground">{t("documents.ai.notOfficial")}</p>
                {!docAi.data.consented && (
                  <Button variant="outline" onClick={() => setEditingConsent(true)}>
                    {t("documents.ai.turnOn")}
                  </Button>
                )}
              </Card>
            )}
            <UploadCard />
            <DigiLockerCard />
          </div>

          <section aria-labelledby="uploaded-title" className="space-y-4">
            <div className="flex flex-wrap items-end justify-between gap-2">
              <h2 id="uploaded-title" className="text-xl font-semibold">
                {t("documents.uploadedTitle", { count: docs.length })}
              </h2>
              {docs.length > 0 && (
                <p
                  className="text-sm font-medium text-muted-foreground"
                  data-testid="readiness"
                >
                  {t("documents.readiness", { ready, total: docs.length })}
                </p>
              )}
            </div>
            {documents.isLoading && (
              <p aria-busy="true">{t("common.loading")}</p>
            )}
            <FormError error={documents.error} />
            {documents.data && docs.length === 0 && (
              <Card className="border-dashed text-center">
                <p>{t("documents.empty")}</p>
              </Card>
            )}
            {docs.map((doc) => (
              <div key={doc.id} id={`doc-${doc.id}`} className="scroll-mt-24">
                <DocumentCard
                  doc={doc}
                  focusFieldId={doc.id === focusDoc ? focusField : undefined}
                />
              </div>
            ))}
          </section>

          {docs.length > 0 && <ConsistencyPanel />}
        </div>

        <aside className="space-y-6">
          <Card>
            <h2 className="flex items-center gap-2 font-semibold">
              <Camera aria-hidden="true" className="h-5 w-5 text-primary" />
              {t("documents.tipsTitle")}
            </h2>
            <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-muted-foreground">
              {(
                ["page", "light", "formats", "aadhaar", "retention"] as const
              ).map((k) => (
                <li key={k}>{t(`documents.tips.${k}`)}</li>
              ))}
            </ul>
          </Card>
          <NotificationsCard />

          <Card className="space-y-2">
            <h2 className="text-lg font-semibold">
              {t("documents.privacyTitle")}
            </h2>
            <p className="text-sm text-muted-foreground">
              {t("consent.retention")}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => setEditingConsent(true)}>
                {t("consent.change")}
              </Button>
              <Button
                variant="outline"
                disabled={docs.length === 0 || deleteAll.isPending}
                onClick={() => {
                  if (window.confirm(t("documents.deleteAllConfirm")))
                    deleteAll.mutate();
                }}
              >
                {t("documents.deleteAll")}
              </Button>
              <Button
                variant="outline"
                onClick={() => void download("/api/me/export", "my_data.json")}
              >
                {t("documents.exportData")}
              </Button>
              <Button
                variant="outline"
                disabled={deleteAccount.isPending}
                onClick={() => {
                  if (window.confirm(t("documents.deleteAccountConfirm")))
                    deleteAccount.mutate();
                }}
              >
                {t("documents.deleteAccount")}
              </Button>
            </div>
            <FormError error={deleteAccount.error} />
          </Card>
        </aside>
      </div>
    </div>
  );
}
