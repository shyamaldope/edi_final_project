/** Student self-registration. Other roles are created by the super admin. */
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { useRegister } from "@/features/auth/hooks";

export function RegisterPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const registerMutation = useRegister();
  const [form, setForm] = useState({ full_name: "", email: "", password: "" });

  function update(field: keyof typeof form) {
    return (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [field]: e.target.value });
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    registerMutation.mutate(
      { ...form, preferred_language: i18n.resolvedLanguage ?? "en" },
      { onSuccess: () => navigate("/login", { state: { registered: true } }) },
    );
  }

  return (
    <Card className="mx-auto max-w-md">
      <CardTitle>{t("auth.register.title")}</CardTitle>
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <div className="space-y-1">
          <Label htmlFor="full_name">{t("auth.fullName")}</Label>
          <Input id="full_name" autoComplete="name" required value={form.full_name} onChange={update("full_name")} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="email">{t("auth.email")}</Label>
          <Input id="email" type="email" autoComplete="email" required value={form.email} onChange={update("email")} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="password">{t("auth.password")}</Label>
          <Input
            id="password"
            type="password"
            autoComplete="new-password"
            minLength={8}
            required
            aria-describedby="password-hint"
            value={form.password}
            onChange={update("password")}
          />
          <p id="password-hint" className="text-sm text-muted-foreground">
            {t("auth.register.passwordHint")}
          </p>
        </div>
        <FormError error={registerMutation.error} />
        <Button type="submit" className="w-full" disabled={registerMutation.isPending}>
          {registerMutation.isPending ? t("auth.register.submitting") : t("auth.register.submit")}
        </Button>
      </form>
      <p className="mt-4 text-center">
        <Link to="/login" className="text-primary underline">
          {t("auth.register.haveAccount")}
        </Link>
      </p>
    </Card>
  );
}
