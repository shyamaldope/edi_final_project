/**
 * CSC Operator Assisted Eligibility Checking Workflow (SPEC F14/F16):
 * 1. Dashboard with today's statistics & active sessions
 * 2. Citizen Consent & Assistance ID creation
 * 3. Guided 6-step workflow (Profile -> Scheme & Eligibility -> Documents -> Report -> Cleanup)
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Disclaimer } from "@/components/Disclaimer";
import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useSession } from "@/features/auth/hooks";
import {
  type OperatorSession,
  useEndSession,
  useOperatorDashboard,
  useStartSession,
} from "@/features/operator/api";
import { OperatorDashboardView } from "@/features/operator/OperatorDashboardView";
import { OperatorSessionWorkflow } from "@/features/operator/OperatorSessionWorkflow";

export function OperatorPage() {
  const { t, i18n } = useTranslation();
  const { data: user } = useSession();
  const dashboard = useOperatorDashboard();
  const start = useStartSession();
  const end = useEndSession();

  const [session, setSession] = useState<OperatorSession | null>(null);
  const [startingNew, setStartingNew] = useState(false);
  const [consent, setConsent] = useState(false);
  const [expiredNotice, setExpiredNotice] = useState(false);
  const [citizenLang, setCitizenLang] = useState(
    ["en", "mr", "hi"].includes(i18n.language) ? i18n.language : "mr",
  );

  if (session) {
    return (
      <OperatorSessionWorkflow
        session={session}
        onBackToDashboard={() => setSession(null)}
        onEnded={() => {
          setSession(null);
          setStartingNew(false);
          setConsent(false);
          setExpiredNotice(false);
        }}
        onExpired={() => {
          setSession(null);
          setStartingNew(false);
          setConsent(false);
          setExpiredNotice(true);
        }}
      />
    );
  }

  if (startingNew) {
    return (
      <div className="space-y-6">
        <PageHeader
          eyebrow={t("roles.operator")}
          title={t("operator.title")}
          description={t("operator.intro")}
        />
        <Disclaimer />
        <Card className="max-w-3xl space-y-4">
          <div className="rounded-md border border-border bg-muted p-4">
            <p className="font-medium">{t("operator.readAloud")}</p>
            <p className="mt-2">{t("operator.consentText")}</p>
          </div>

          <label className="flex flex-col gap-1 text-sm sm:max-w-xs">
            <span className="font-medium">{t("operator.citizenLanguage")}</span>
            <select
              className="min-h-10 rounded-md border border-border bg-background px-2"
              value={citizenLang}
              onChange={(e) => setCitizenLang(e.target.value)}
            >
              <option value="mr">{t("languages.mr", "Marathi")}</option>
              <option value="hi">{t("languages.hi", "Hindi")}</option>
              <option value="en">{t("languages.en", "English")}</option>
            </select>
          </label>

          <label className="flex items-start gap-3">
            <input
              type="checkbox"
              className="mt-1 h-5 w-5"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
            />
            <span>{t("operator.consentBox")}</span>
          </label>
          <FormError error={start.error} />
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              onClick={() => {
                setStartingNew(false);
                setConsent(false);
              }}
            >
              {t("common.back", "Back")}
            </Button>
            <Button
              disabled={!consent || start.isPending}
              onClick={() =>
                start.mutate(citizenLang, {
                  onSuccess: (s) => {
                    setSession(s);
                    setStartingNew(false);
                    setConsent(false);
                  },
                })
              }
            >
              {t("operator.start")}
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {expiredNotice && (
        <div
          role="alert"
          className="rounded-lg border border-warn/50 bg-warn-soft p-3 text-sm text-warn"
        >
          {t("operator.sessionExpiredCleared")}
        </div>
      )}
      <OperatorDashboardView
        dashboard={dashboard.data}
        isLoading={dashboard.isLoading}
        error={dashboard.error}
        readOnly={user?.role === "super_admin"}
        onStartNew={() => {
          setConsent(false);
          setExpiredNotice(false);
          setStartingNew(true);
        }}
        onResume={(s) => {
          setExpiredNotice(false);
          setSession(s);
        }}
        onEndSession={(s) => end.mutate({ id: s.id, stepsDone: ["consent"] })}
        endingId={end.isPending ? ((typeof end.variables === "number" ? end.variables : end.variables?.id) ?? null) : null}
      />
    </div>
  );
}
