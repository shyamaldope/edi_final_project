/**
 * Student area, step 2 of the wizard (SPEC §8): add documents and check what was
 * read from them. Consent comes first; a readiness meter shows progress.
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { StudentNav } from "@/components/StudentNav";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useDeleteAccount } from "@/features/auth/hooks";
import { useConsents, useDeleteAllDocuments, useDocuments } from "@/features/documents/api";
import { ConsentCard } from "@/features/documents/ConsentCard";
import { ConsistencyPanel } from "@/features/documents/ConsistencyPanel";
import { DocumentCard } from "@/features/documents/DocumentCard";
import { UploadCard } from "@/features/documents/UploadCard";
import { DigiLockerCard } from "@/features/notifications/DigiLockerCard";
import { NotificationsCard } from "@/features/notifications/NotificationsCard";
import { download } from "@/features/results/api";

export function StudentDocumentsPage() {
  const { t } = useTranslation();
  const consents = useConsents();
  const checkGranted = consents.data?.some((c) => c.purpose === "check" && c.granted) ?? false;
  const documents = useDocuments(checkGranted);
  const deleteAll = useDeleteAllDocuments();
  const deleteAccount = useDeleteAccount();
  const [editingConsent, setEditingConsent] = useState(false);
  const [params] = useSearchParams();
  const focusDoc = Number(params.get("doc") ?? NaN);
  const focusField = params.get("field") ? Number(params.get("field")) : undefined;

  if (consents.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (consents.error || !consents.data) return <FormError error={consents.error} />;

  if (!checkGranted || editingConsent) {
    return <ConsentCard consents={consents.data} onDone={() => setEditingConsent(false)} />;
  }

  const docs = documents.data ?? [];
  const ready = docs.filter((d) => d.status === "ready" && d.confirmed).length;

  return (
    <div className="space-y-6">
      <StudentNav />
      <Card>
        <CardTitle>{t("documents.title")}</CardTitle>
        <p className="text-muted-foreground">{t("documents.intro")}</p>
        <div className="mt-4">
          <p className="font-medium" data-testid="readiness">
            {t("documents.readiness", { ready, total: docs.length })}
          </p>
          <div
            className="mt-2 h-3 w-full overflow-hidden rounded-full bg-muted"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={docs.length}
            aria-valuenow={ready}
            aria-label={t("documents.readiness", { ready, total: docs.length })}
          >
            <div className="h-full bg-ok" style={{ width: docs.length ? `${(100 * ready) / docs.length}%` : "0%" }} />
          </div>
        </div>
      </Card>

      <UploadCard />
      <DigiLockerCard />

      {documents.isLoading && <p aria-busy="true">{t("common.loading")}</p>}
      <FormError error={documents.error} />
      {documents.data && docs.length === 0 && (
        <Card>
          <p>{t("documents.empty")}</p>
        </Card>
      )}
      {docs.map((doc) => (
        <DocumentCard key={doc.id} doc={doc} focusFieldId={doc.id === focusDoc ? focusField : undefined} />
      ))}

      {docs.length > 0 && <ConsistencyPanel />}

      <NotificationsCard />

      <Card className="space-y-2">
        <h2 className="text-lg font-semibold">{t("documents.privacyTitle")}</h2>
        <p className="text-sm text-muted-foreground">{t("consent.retention")}</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => setEditingConsent(true)}>
            {t("consent.change")}
          </Button>
          <Button
            variant="outline"
            disabled={docs.length === 0 || deleteAll.isPending}
            onClick={() => {
              if (window.confirm(t("documents.deleteAllConfirm"))) deleteAll.mutate();
            }}
          >
            {t("documents.deleteAll")}
          </Button>
          <Button variant="outline" onClick={() => void download("/api/me/export", "my_data.json")}>
            {t("documents.exportData")}
          </Button>
          <Button
            variant="outline"
            disabled={deleteAccount.isPending}
            onClick={() => {
              if (window.confirm(t("documents.deleteAccountConfirm"))) deleteAccount.mutate();
            }}
          >
            {t("documents.deleteAccount")}
          </Button>
        </div>
        <FormError error={deleteAccount.error} />
      </Card>
    </div>
  );
}
