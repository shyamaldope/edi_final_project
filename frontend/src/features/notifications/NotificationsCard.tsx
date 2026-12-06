/**
 * Email preferences (SPEC F15). Emails need the "notifications" consent first;
 * then the student picks which kinds they want. The report email is sent on request.
 */
import { Mail } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

import { NOTIFICATION_KINDS, type NotificationKind, useEmailReport, useHistory, usePrefs, useSavePrefs } from "./api";

export function NotificationsCard() {
  const { t } = useTranslation();
  const prefs = usePrefs();
  const save = useSavePrefs();
  const report = useEmailReport();
  const history = useHistory();
  const [chosen, setChosen] = useState<NotificationKind[]>([]);

  useEffect(() => {
    if (prefs.data) setChosen(prefs.data.kinds);
  }, [prefs.data]);

  if (!prefs.data) return null;
  const consent = prefs.data.consent;
  // "report" is sent only when the student asks, so it is not a subscription
  const kinds = NOTIFICATION_KINDS.filter((k) => k !== "report");

  return (
    <Card className="space-y-3">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Mail aria-hidden="true" className="h-5 w-5" />
        {t("notifications.title")}
      </h2>
      {!consent && <p className="text-sm text-muted-foreground">{t("notifications.needConsent")}</p>}
      <fieldset className="space-y-2" disabled={!consent}>
        <legend className="sr-only">{t("notifications.title")}</legend>
        {kinds.map((kind) => (
          <label key={kind} className="flex items-center gap-3">
            <input
              type="checkbox"
              className="h-5 w-5"
              checked={chosen.includes(kind)}
              onChange={(e) => setChosen(e.target.checked ? [...chosen, kind] : chosen.filter((k) => k !== kind))}
            />
            {t(`notifications.kinds.${kind}`)}
          </label>
        ))}
      </fieldset>
      <FormError error={save.error ?? report.error} />
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={!consent || save.isPending} onClick={() => save.mutate(chosen)}>
          {t("notifications.save")}
        </Button>
        <Button variant="outline" disabled={!consent || report.isPending} onClick={() => report.mutate()}>
          {t("notifications.emailReport")}
        </Button>
      </div>
      {save.isSuccess && <p role="status">{t("notifications.saved")}</p>}
      {report.data && <p role="status">{t(`notifications.result.${report.data.result}`, report.data.result)}</p>}
      {history.data && history.data.length > 0 && (
        <details>
          <summary className="cursor-pointer">{t("notifications.history", { count: history.data.length })}</summary>
          <ul className="mt-2 space-y-1 text-sm">
            {history.data.slice(0, 10).map((m, i) => (
              <li key={i}>
                {new Date(m.created_at).toLocaleDateString()} · {t(`notifications.kinds.${m.kind}`)} · {m.subject}
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}
