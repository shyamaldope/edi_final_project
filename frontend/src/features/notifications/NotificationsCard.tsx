/**
 * Email preferences (SPEC F15). Emails need the "notifications" consent first;
 * then the student picks which kinds they want. Shows the active recipient email,
 * delivery mode (SMTP vs local console), and delivery history with status.
 */
import { Mail, Pencil } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

import {
  NOTIFICATION_KINDS,
  type NotificationKind,
  useEmailReport,
  useHistory,
  usePrefs,
  useSavePrefs,
  useUpdateNotificationEmail,
} from "./api";

export function NotificationsCard() {
  const { t } = useTranslation();
  const prefs = usePrefs();
  const save = useSavePrefs();
  const report = useEmailReport();
  const updateEmail = useUpdateNotificationEmail();
  const history = useHistory();
  const [chosen, setChosen] = useState<NotificationKind[]>([]);
  const [editingEmail, setEditingEmail] = useState(false);
  const [emailInput, setEmailInput] = useState("");
  const [emailError, setEmailError] = useState<string | null>(null);

  useEffect(() => {
    if (prefs.data) setChosen(prefs.data.kinds);
  }, [prefs.data]);

  if (!prefs.data) return null;
  const consent = prefs.data.consent;
  // "report" is sent only when the student asks, so it is not a subscription
  const kinds = NOTIFICATION_KINDS.filter((k) => k !== "report");

  const saveEmail = (e: React.FormEvent) => {
    e.preventDefault();
    setEmailError(null);
    const trimmed = emailInput.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(trimmed)) {
      setEmailError(t("notifications.invalidEmail"));
      return;
    }
    updateEmail.mutate(trimmed, {
      onSuccess: () => setEditingEmail(false),
    });
  };

  return (
    <Card className="space-y-3">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Mail aria-hidden="true" className="h-5 w-5" />
        {t("notifications.title")}
      </h2>

      {prefs.data.email && (
        <div className="space-y-1 rounded-md border border-border p-2.5 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              <span className="text-muted-foreground">{t("notifications.recipient")}: </span>
              <span className="font-medium">{prefs.data.email}</span>
            </span>
            {!editingEmail && (
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  setEmailInput(prefs.data?.email ?? "");
                  setEmailError(null);
                  setEditingEmail(true);
                }}
              >
                <Pencil aria-hidden="true" className="h-3.5 w-3.5" />
                {t("notifications.changeEmail")}
              </Button>
            )}
          </div>
          {prefs.data.delivery_mode === "console" && (
            <p className="text-xs text-muted-foreground">{t("notifications.consoleModeNote")}</p>
          )}
          {editingEmail && (
            <form className="mt-2 flex flex-wrap gap-2" onSubmit={saveEmail} noValidate>
              <Input
                type="email"
                aria-label={t("notifications.recipient")}
                aria-invalid={Boolean(emailError)}
                aria-describedby={emailError ? "notif-email-err" : undefined}
                value={emailInput}
                onChange={(e) => {
                  setEmailInput(e.target.value);
                  if (emailError) setEmailError(null);
                }}
                className="max-w-xs"
                required
              />
              <Button type="submit" disabled={updateEmail.isPending}>
                {t("common.save")}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setEditingEmail(false)}>
                {t("common.cancel")}
              </Button>
              {emailError && (
                <p id="notif-email-err" role="alert" className="w-full text-xs text-fail">
                  {emailError}
                </p>
              )}
            </form>
          )}
        </div>
      )}

      {!consent && <p className="text-sm text-muted-foreground">{t("notifications.needConsent")}</p>}
      <fieldset className="space-y-2" disabled={!consent}>
        <legend className="sr-only">{t("notifications.title")}</legend>
        {kinds.map((kind) => (
          <label key={kind} className="flex items-center gap-3">
            <input
              type="checkbox"
              className="h-5 w-5"
              checked={chosen.includes(kind)}
              onChange={(e) =>
                setChosen(e.target.checked ? [...chosen, kind] : chosen.filter((k) => k !== kind))
              }
            />
            {t(`notifications.kinds.${kind}`)}
          </label>
        ))}
      </fieldset>
      <FormError error={save.error ?? report.error ?? updateEmail.error} />
      <div className="flex flex-wrap gap-2">
        <Button
          variant="outline"
          disabled={!consent || save.isPending}
          onClick={() => save.mutate(chosen)}
        >
          {t("notifications.save")}
        </Button>
        <Button
          variant="outline"
          disabled={!consent || report.isPending}
          onClick={() => report.mutate()}
        >
          {t("notifications.emailReport")}
        </Button>
      </div>
      {save.isSuccess && <p role="status">{t("notifications.saved")}</p>}
      {report.data && (
        <p role="status">
          {t(
            `notifications.result.${
              report.data.result === "sent" && prefs.data.delivery_mode === "console"
                ? "console_only"
                : report.data.result
            }`,
            report.data.result,
          )}
        </p>
      )}
      {history.data && history.data.length > 0 && (
        <details>
          <summary className="cursor-pointer">
            {t("notifications.history", { count: history.data.length })}
          </summary>
          <ul className="mt-2 space-y-2 text-sm">
            {history.data.slice(0, 10).map((m, i) => {
              const isConsole = m.status === "console_only" || m.channel === "console";
              const badgeTone = isConsole
                ? "warn"
                : m.status === "sent"
                  ? "ok"
                  : m.status === "queued"
                    ? "warn"
                    : "fail";
              const badgeLabel = isConsole
                ? t("notifications.status.console_only")
                : t(`notifications.status.${m.status}`, m.status);
              return (
                <li key={i} className="rounded border border-border p-2">
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="font-medium">{m.subject}</span>
                    <StatusBadge status={badgeTone} label={badgeLabel} />
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {new Date(m.created_at).toLocaleString()} · {t(`notifications.kinds.${m.kind}`)}
                    {m.recipient ? ` · ${m.recipient}` : ""}
                    {m.error ? ` · ${m.error}` : ""}
                  </p>
                </li>
              );
            })}
          </ul>
        </details>
      )}
    </Card>
  );
}
