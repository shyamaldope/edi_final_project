/**
 * Consent per purpose (SPEC §9, DPDP Act 2023). "check" is needed to upload;
 * the others are optional and can be changed at any time. "ai_cloud" (reading documents
 * with Google Gemini) is only offered when the server has Gemini set up. Even with this
 * consent Gemini is used only when the other gates pass (tier, age 18+); the card says why not.
 */
import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

import { CONSENT_PURPOSES, type Consent, type ConsentPurpose, useDocAi, useSetConsents } from "./api";

const AI_GATE_NOTES = ["tier_off", "not_demo_account", "age_unknown", "under_18"] as const;

export function ConsentCard({ consents, onDone }: { consents: Consent[]; onDone?: () => void }) {
  const { t } = useTranslation();
  const save = useSetConsents();
  const docAi = useDocAi();
  const shown = CONSENT_PURPOSES.filter((p) => p !== "ai_cloud" || docAi.data?.available);
  // Gates other than consent itself that keep Gemini off for this student (J1).
  const aiBlocked = AI_GATE_NOTES.find((r) => r === docAi.data?.reason);
  const [choices, setChoices] = useState<Record<ConsentPurpose, boolean>>(() => {
    const initial = {
      check: false,
      store_vault: false,
      share_institute: false,
      notifications: false,
      ai_cloud: false,
    };
    for (const c of consents) initial[c.purpose] = c.granted;
    return initial;
  });

  return (
    <Card>
      <h2 className="mb-2 flex items-center gap-2 text-xl font-semibold">
        <ShieldCheck aria-hidden="true" className="h-6 w-6" />
        {t("consent.title")}
      </h2>
      <p className="mb-4 text-muted-foreground">{t("consent.intro")}</p>
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          const offered = Object.fromEntries(shown.map((p) => [p, choices[p]]));
          save.mutate(offered, { onSuccess: () => onDone?.() });
        }}
      >
        {shown.map((purpose) => (
          <label key={purpose} className="flex items-start gap-3 rounded-md border border-border p-3">
            <input
              type="checkbox"
              className="mt-1 h-5 w-5"
              checked={choices[purpose]}
              onChange={(e) => setChoices({ ...choices, [purpose]: e.target.checked })}
            />
            <span>
              <span className="block font-medium">
                {t(`consent.purposes.${purpose}.title`)}
                {purpose === "check" && ` (${t("consent.required")})`}
              </span>
              <span className="block text-sm text-muted-foreground">
                {t(`consent.purposes.${purpose}.body`)}
              </span>
              {purpose === "ai_cloud" && aiBlocked && (
                <span className="mt-1 block text-sm font-medium text-warn">{t(`consent.aiGate.${aiBlocked}`)}</span>
              )}
            </span>
          </label>
        ))}
        <p className="text-sm text-muted-foreground">{t("consent.retention")}</p>
        <FormError error={save.error} />
        <Button type="submit" disabled={save.isPending}>
          {t("consent.save")}
        </Button>
      </form>
    </Card>
  );
}
