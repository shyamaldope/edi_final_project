/**
 * One sign-in for every role. After login the user lands in their own workspace
 * (homePath by role); the API enforces the role on every request.
 * In local development only, the seeded demo account e-mails are listed (the
 * password is the SEED_DEMO_PASSWORD from .env.example and is never shown).
 */
import { CheckCircle2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { useLogin, useSession } from "@/features/auth/hooks";
import { homePath } from "@/features/auth/roles";

const DEMO_ACCOUNTS = [
  { email: "student@demo.test", role: "student" },
  { email: "institute@demo.test", role: "institute_admin" },
  { email: "operator@demo.test", role: "operator" },
  { email: "admin@demo.test", role: "super_admin" },
] as const;

export function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const { data: user } = useSession();
  const loginMutation = useLogin();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [touched, setTouched] = useState(false);
  const justRegistered = (location.state as { registered?: boolean } | null)
    ?.registered;
  const rawNext = searchParams.get("next");
  const safeNext = rawNext && rawNext.startsWith("/") && !rawNext.startsWith("//") ? rawNext : null;

  if (user) return <Navigate to={safeNext ?? homePath(user.role)} replace />;

  const emailInvalid = touched && !/^\S+@\S+\.\S+$/.test(email);
  const passwordMissing = touched && password.length === 0;

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    if (!/^\S+@\S+\.\S+$/.test(email) || password.length === 0) return;
    loginMutation.mutate(
      { email, password },
      { onSuccess: (u) => navigate(safeNext ?? homePath(u.role), { replace: true }) },
    );
  }

  return (
    <div className="mx-auto grid max-w-5xl gap-8 lg:grid-cols-2">
      <section className="relative overflow-hidden rounded-2xl bg-[#090D16] p-8 text-white shadow-lg">
        <div
          className="pointer-events-none absolute -top-16 right-0 h-56 w-56 rounded-full bg-blue-500/20 blur-3xl"
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute -bottom-16 left-0 h-48 w-48 rounded-full bg-emerald-500/15 blur-3xl"
          aria-hidden="true"
        />
        <div className="relative">
        <h2 className="text-2xl font-bold">{t("loginInfo.title")}</h2>
        <p className="mt-2 text-white/80">{t("loginInfo.text")}</p>
        <ul className="mt-6 space-y-3">
          {(
            [
              "student",
              "institute_admin",
              "operator",
              "super_admin",
            ] as const
          ).map((role) => (
            <li key={role} className="flex gap-3">
              <CheckCircle2
                aria-hidden="true"
                className="mt-0.5 h-5 w-5 shrink-0 text-accent"
              />
              <span>
                <span className="font-semibold">{t(`roles.${role}`)}</span>
                <span className="block text-sm text-white/70">
                  {t(`loginInfo.lands.${role}`)}
                </span>
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-6 text-sm text-white/70">{t("loginInfo.staffNote")}</p>
        </div>
      </section>

      <div className="space-y-4">
        <Card>
          <CardTitle pageTitle className="text-2xl">
            {t("auth.login.title")}
          </CardTitle>
          {justRegistered && (
            <p role="status" className="mb-4 rounded-md bg-ok-soft p-3 text-ok">
              {t("auth.register.success")}
            </p>
          )}
          <form onSubmit={onSubmit} className="space-y-4" noValidate>
            <div className="space-y-1">
              <Label htmlFor="email">{t("auth.email")}</Label>
              <Input
                id="email"
                type="email"
                autoComplete="email"
                required
                aria-invalid={emailInvalid}
                aria-describedby={emailInvalid ? "email-error" : undefined}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
              {emailInvalid && (
                <p id="email-error" className="text-sm text-fail">
                  {t("auth.emailInvalid")}
                </p>
              )}
            </div>
            <div className="space-y-1">
              <Label htmlFor="password">{t("auth.password")}</Label>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                aria-invalid={passwordMissing}
                aria-describedby={
                  passwordMissing ? "password-error" : undefined
                }
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              {passwordMissing && (
                <p id="password-error" className="text-sm text-fail">
                  {t("auth.passwordRequired")}
                </p>
              )}
            </div>
            <FormError error={loginMutation.error} />
            <Button
              type="submit"
              className="w-full"
              disabled={loginMutation.isPending}
            >
              {loginMutation.isPending
                ? t("auth.login.submitting")
                : t("auth.login.submit")}
            </Button>
          </form>
          <p className="mt-4 text-center">
            <Link to="/register" className="text-primary underline">
              {t("auth.login.noAccount")}
            </Link>
          </p>
        </Card>

        {import.meta.env.DEV && (
          <Card className="border-dashed">
            <h2 className="font-semibold">{t("loginInfo.demoTitle")}</h2>
            <p className="mb-3 text-sm text-muted-foreground">
              {t("loginInfo.demoText")}
            </p>
            <div className="flex flex-wrap gap-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <Button
                  key={acc.email}
                  type="button"
                  variant="outline"
                  className="text-sm"
                  onClick={() => setEmail(acc.email)}
                >
                  {t(`roles.${acc.role}`)}
                </Button>
              ))}
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}
