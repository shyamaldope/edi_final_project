import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { useLogin, useSession } from "@/features/auth/hooks";
import { homePath } from "@/features/auth/roles";

export function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const { data: user } = useSession();
  const loginMutation = useLogin();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const justRegistered = (location.state as { registered?: boolean } | null)?.registered;

  if (user) return <Navigate to={homePath(user.role)} replace />;

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    loginMutation.mutate(
      { email, password },
      { onSuccess: (u) => navigate(homePath(u.role), { replace: true }) },
    );
  }

  return (
    <Card className="mx-auto max-w-md">
      <CardTitle>{t("auth.login.title")}</CardTitle>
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
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="password">{t("auth.password")}</Label>
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <FormError error={loginMutation.error} />
        <Button type="submit" className="w-full" disabled={loginMutation.isPending}>
          {loginMutation.isPending ? t("auth.login.submitting") : t("auth.login.submit")}
        </Button>
      </form>
      <p className="mt-4 text-center">
        <Link to="/register" className="text-primary underline">
          {t("auth.login.noAccount")}
        </Link>
      </p>
    </Card>
  );
}
