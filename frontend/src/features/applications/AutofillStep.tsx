/**
 * Autofill assistant step (journey v2 Step 8, section 6). Optional: the application
 * sheet and pack always work without it.
 *
 * Only after the review gate (approved, nothing changed since) the student can get a
 * one-time code (5 minutes) to type into the browser extension. The extension then
 * fills only recorded fields of the page the student has open, after a dry run, and
 * stops. Real portal pages have no recorded fields yet, so today it works on the MOCK
 * portal only, and this step says so.
 */
import { useMutation } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { useTranslation } from "react-i18next";

import { apiFetch } from "@/api/client";
import { Button } from "@/components/ui/button";
import type { Workspace } from "@/features/applications/api";

interface FillCode {
  code: string;
  expires_at: string;
}

export function AutofillStep({ w }: { w: Workspace }) {
  const { t } = useTranslation();
  const getCode = useMutation({
    mutationFn: () =>
      apiFetch<FillCode>(`/api/applications/${encodeURIComponent(w.scheme_id)}/fill-code`, {
        method: "POST",
      }),
  });
  const mockPage = `/mock-portal/scheme-${w.scheme_id}.html`;
  // only researched schemes have their own (mock) scheme page
  const hasSchemePage = (w.form_maps ?? []).includes(w.scheme_id);
  const profilePage = w.portal === "NSP" ? "/mock-portal/nsp-otr.html" : "/mock-portal/mahadbt-profile.html";

  return (
    <div className="space-y-3 text-sm" data-testid="autofill-step">
      <p className="text-muted-foreground">{t("apply.autofill.intro")}</p>
      <p className="rounded-md bg-warn-soft p-2 text-warn">{t("apply.autofill.mockOnly")}</p>
      {!w.fill_ready ? (
        <p data-testid="autofill-locked">{t("apply.autofill.locked")}</p>
      ) : getCode.data ? (
        <div className="space-y-1" data-testid="autofill-code">
          <p>{t("apply.autofill.codeIntro")}</p>
          <p className="font-mono text-2xl font-bold tracking-widest">{getCode.data.code}</p>
          <p className="text-xs text-muted-foreground">
            {t("apply.autofill.expires", { time: new Date(getCode.data.expires_at).toLocaleTimeString() })}
          </p>
        </div>
      ) : (
        <Button type="button" variant="outline" disabled={getCode.isPending} onClick={() => getCode.mutate()}>
          <KeyRound aria-hidden="true" className="h-4 w-4" />
          {t("apply.autofill.getCode")}
        </Button>
      )}
      {getCode.isError && <p className="text-fail">{t("apply.autofill.codeError")}</p>}
      <ol className="list-decimal space-y-1 pl-5 text-muted-foreground">
        <li>{t("apply.autofill.step1")}</li>
        <li>{t("apply.autofill.step2")}</li>
        <li>{t("apply.autofill.step3")}</li>
      </ol>
      <p className="text-xs">
        {t("apply.autofill.tryMock")}{" "}
        <a className="text-primary underline" href={profilePage} target="_blank" rel="noreferrer">
          {t("apply.autofill.mockProfile")}
        </a>
        {hasSchemePage && (
          <>
            {" · "}
            <a className="text-primary underline" href={mockPage} target="_blank" rel="noreferrer">
              {t("apply.autofill.mockScheme")}
            </a>
          </>
        )}
      </p>
    </div>
  );
}
