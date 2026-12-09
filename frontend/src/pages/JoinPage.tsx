/**
 * /join/:token: Student invitation acceptance, email verification, and explicit consent.
 * 1. Publicly inspects the invitation token (valid, used, expired, revoked).
 * 2. Unauthenticated existing students -> Log in with invited email -> Accept.
 * 3. Unauthenticated new students -> Send verification code to invited email ->
 *    Verify code + register -> Account created & linked (no duplicates).
 * 4. Authenticated student -> Verifies email match -> Links to institution ->
 *    Explicitly asks to Grant or Decline `share_institute` consent.
 */
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { useLogout, useSession } from "@/features/auth/hooks";
import { useSetConsents } from "@/features/documents/api";
import {
  type Membership,
  useInviteInfo,
  useJoin,
  useRegisterAndAcceptInvite,
  useSendInviteCode,
} from "@/features/institute/api";

export function JoinPage() {
  const { t, i18n } = useTranslation();
  const { token = "" } = useParams();
  const { data: user, isLoading: authLoading } = useSession();
  const logout = useLogout();
  const info = useInviteInfo(token);
  const join = useJoin();
  const sendCode = useSendInviteCode(token);
  const registerAccept = useRegisterAndAcceptInvite(token);
  const setConsents = useSetConsents();

  const [membership, setMembership] = useState<Membership | null>(null);
  const [consentChoice, setConsentChoice] = useState<"granted" | "declined" | null>(null);
  const [codeSent, setCodeSent] = useState(false);
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const joinTriggeredForRef = useRef<string | null>(null);
  const invite = info.data;
  const emailMatches =
    Boolean(user && invite && user.email.toLowerCase() === invite.email.toLowerCase());

  // When an authenticated student with matching email opens a valid invite, accept it once.
  useEffect(() => {
    const key = user && invite ? `${token}:${user.id}` : null;
    if (
      key &&
      invite?.status === "valid" &&
      user?.role === "student" &&
      emailMatches &&
      !membership &&
      joinTriggeredForRef.current !== key &&
      !join.isPending &&
      !join.isSuccess &&
      !join.isError
    ) {
      joinTriggeredForRef.current = key;
      join.mutate(token, { onSuccess: (m) => setMembership(m) });
    }
  }, [invite, user, emailMatches, membership, join, token]);

  function handleRegisterSubmit(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    if (!fullName.trim()) {
      setFormError(t("auth.register.errors.nameRequired"));
      return;
    }
    if (password.length < 8) {
      setFormError(t("auth.register.errors.passwordShort"));
      return;
    }
    if (code.trim().length < 4) {
      setFormError(t("join.codeRequired"));
      return;
    }
    registerAccept.mutate(
      {
        full_name: fullName.trim(),
        password,
        code: code.trim(),
        preferred_language: i18n.resolvedLanguage ?? "en",
      },
      { onSuccess: (res) => setMembership(res.membership) },
    );
  }

  function handleConsent(granted: boolean) {
    setConsents.mutate(
      { share_institute: granted },
      {
        onSuccess: () => {
          setConsentChoice(granted ? "granted" : "declined");
          if (membership) setMembership({ ...membership, sharing: granted });
        },
      },
    );
  }

  if (info.isLoading || authLoading) {
    return (
      <Card>
        <p aria-busy="true">{t("common.loading")}</p>
      </Card>
    );
  }

  if (info.isError || !invite) {
    return (
      <Card className="mx-auto max-w-xl space-y-3">
        <CardTitle pageTitle>{t("join.title")}</CardTitle>
        <FormError error={info.error} />
        <p>{t("join.invalid")}</p>
        <Link to="/" className="inline-flex min-h-11 items-center font-medium underline">
          {t("notFound.back")}
        </Link>
      </Card>
    );
  }

  if (membership) {
    return (
      <Card className="mx-auto max-w-xl space-y-4">
        <CardTitle pageTitle>{t("join.title")}</CardTitle>
        <div role="status" className="space-y-2 rounded-lg border border-border bg-muted/40 p-4">
          <p className="font-medium">{t("join.joined", { name: membership.name })}</p>
          <p className="text-sm text-muted-foreground">
            {membership.sharing ? t("join.sharing") : t("join.notSharing")}
          </p>
        </div>

        <div className="space-y-3 rounded-lg border border-border p-4">
          <h2 className="font-semibold">{t("join.consentPromptTitle")}</h2>
          <p className="text-sm text-muted-foreground">
            {t("join.consentPromptBody", { name: membership.name })}
          </p>
          <FormError error={setConsents.error} />
          <div className="flex flex-wrap gap-2">
            <Button disabled={setConsents.isPending} onClick={() => handleConsent(true)}>
              {t("join.grantConsent")}
            </Button>
            <Button
              variant="outline"
              disabled={setConsents.isPending}
              onClick={() => handleConsent(false)}
            >
              {t("join.declineConsent")}
            </Button>
          </div>
          {consentChoice && (
            <p role="status" className="text-sm font-medium">
              {consentChoice === "granted" ? t("join.consentSavedGranted") : t("join.consentSavedDeclined")}
            </p>
          )}
        </div>

        <Link to="/student" className="inline-flex min-h-11 items-center font-medium underline">
          {t("join.toDocuments")}
        </Link>
      </Card>
    );
  }

  if (invite.status !== "valid") {
    return (
      <Card className="mx-auto max-w-xl space-y-3">
        <CardTitle pageTitle>{t("join.title")}</CardTitle>
        <StatusBadge status="fail" label={t(`join.state.${invite.status}`, invite.status)} />
        <p>{t(`join.stateHelp.${invite.status}`, t("join.invalid"))}</p>
        <Link to="/" className="inline-flex min-h-11 items-center font-medium underline">
          {t("notFound.back")}
        </Link>
      </Card>
    );
  }

  return (
    <Card className="mx-auto max-w-xl space-y-4">
      <CardTitle pageTitle>{t("join.title")}</CardTitle>
      <div className="space-y-1 rounded-lg border border-border bg-muted/40 p-4 text-sm">
        <p className="font-semibold">{invite.institution_name}</p>
        <p>
          {t("join.invitedEmail")}: <span className="font-mono">{invite.email}</span>
        </p>
      </div>

      {!user && invite.account_exists && (
        <div className="space-y-3">
          <p className="text-sm">{t("join.existingAccountHelp", { email: invite.email })}</p>
          <Link
            to={`/login?next=${encodeURIComponent(`/join/${token}`)}`}
            className="inline-flex min-h-11 items-center rounded-md bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground"
          >
            {t("join.loginToAccept")}
          </Link>
        </div>
      )}

      {!user && !invite.account_exists && (
        <div className="space-y-4">
          <p className="text-sm">{t("join.newAccountHelp", { email: invite.email })}</p>
          <div className="space-y-2">
            <Button
              type="button"
              variant="outline"
              disabled={sendCode.isPending}
              onClick={() =>
                sendCode.mutate(undefined, { onSuccess: () => setCodeSent(true) })
              }
            >
              {codeSent ? t("join.resendCode") : t("join.sendCode")}
            </Button>
            {codeSent && (
              <p role="status" className="text-xs text-muted-foreground">
                {invite.delivery_mode === "console"
                  ? t("join.codeSentConsole", { email: invite.email })
                  : t("join.codeSentSmtp", { email: invite.email })}
              </p>
            )}
            <FormError error={sendCode.error} />
          </div>

          <form onSubmit={handleRegisterSubmit} className="space-y-3" noValidate>
            <div className="space-y-1">
              <Label htmlFor="join_code">{t("join.verificationCode")}</Label>
              <Input
                id="join_code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="123456"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="join_name">{t("auth.fullName")}</Label>
              <Input
                id="join_name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="join_password">{t("auth.password")}</Label>
              <Input
                id="join_password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            {formError && <p className="text-sm text-fail">{formError}</p>}
            <FormError error={registerAccept.error} />
            <Button type="submit" disabled={registerAccept.isPending}>
              {t("join.verifyAndJoin")}
            </Button>
          </form>
        </div>
      )}

      {user && !emailMatches && (
        <div className="space-y-3 rounded-lg border border-warn/40 bg-warn-soft p-4 text-sm">
          <p>
            {t("join.emailMismatch", {
              current: user.email,
              invited: invite.email,
            })}
          </p>
          <Button variant="outline" onClick={() => logout.mutate()}>
            {t("nav.logout", "Log out")}
          </Button>
        </div>
      )}

      {user && emailMatches && (
        <div className="space-y-2">
          {join.isPending && <p aria-busy="true">{t("common.loading")}</p>}
          <FormError error={join.error} />
        </div>
      )}
    </Card>
  );
}
