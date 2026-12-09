/** Public self-registration for Students, Citizens, and Institutes (pending admin approval).
 * Privileged staff roles (Operator, Reviewer, Admin) are created strictly by Admin. */
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { useRegister, useRegisterInstitute } from "@/features/auth/hooks";
import { cn } from "@/lib/utils";

type RegType = "student" | "citizen" | "institute";

export function RegisterPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const registerMutation = useRegister();
  const registerInstMutation = useRegisterInstitute();
  const [regType, setRegType] = useState<RegType>("student");
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    institute_name: "",
    institute_code: "",
    district: "",
    address: "",
    contact_phone: "",
    registration_number: "",
  });
  const [clientErrors, setClientErrors] = useState<Record<string, string | undefined>>({});

  function update(field: keyof typeof form) {
    return (e: React.ChangeEvent<HTMLInputElement>) => {
      const val = field === "institute_code" ? e.target.value.toUpperCase() : e.target.value;
      setForm({ ...form, [field]: val });
      setClientErrors((prev) => ({ ...prev, [field]: undefined }));
    };
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const nextErrors: Record<string, string> = {};
    if (!form.full_name.trim()) nextErrors.full_name = t("auth.register.errors.nameRequired");
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim()))
      nextErrors.email = t("auth.register.errors.emailInvalid");
    if (form.password.length < 8) nextErrors.password = t("auth.register.errors.passwordShort");

    if (regType === "institute") {
      if (form.institute_name.trim().length < 3)
        nextErrors.institute_name = t("auth.register.errors.instituteNameRequired");
      if (!/^[A-Z0-9_-]{2,40}$/.test(form.institute_code.trim()))
        nextErrors.institute_code = t("auth.register.errors.instituteCodeInvalid");
      if (form.district.trim().length < 2)
        nextErrors.district = t("auth.register.errors.districtRequired");
      if (form.address.trim().length < 5)
        nextErrors.address = t("auth.register.errors.addressRequired");
      const digits = form.contact_phone.replace(/\D/g, "");
      if (digits.length < 7 || digits.length > 15)
        nextErrors.contact_phone = t("auth.register.errors.phoneInvalid");
    }

    if (Object.keys(nextErrors).length > 0) {
      setClientErrors(nextErrors);
      return;
    }

    const lang = i18n.resolvedLanguage ?? "en";
    if (regType === "institute") {
      registerInstMutation.mutate(
        {
          full_name: form.full_name.trim(),
          email: form.email.trim(),
          password: form.password,
          preferred_language: lang,
          institute_name: form.institute_name.trim(),
          institute_code: form.institute_code.trim(),
          district: form.district.trim(),
          address: form.address.trim(),
          contact_phone: form.contact_phone.trim(),
          registration_number: form.registration_number.trim() || null,
        },
        {
          onSuccess: () =>
            navigate("/login", { state: { registered: true, institutePending: true } }),
        },
      );
      return;
    }

    registerMutation.mutate(
      {
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
        preferred_language: lang,
        account_type: regType,
      },
      { onSuccess: () => navigate("/login", { state: { registered: true } }) },
    );
  }

  const activeError = regType === "institute" ? registerInstMutation.error : registerMutation.error;
  const pending = regType === "institute" ? registerInstMutation.isPending : registerMutation.isPending;

  return (
    <Card className="mx-auto max-w-lg">
      <CardTitle pageTitle className="text-2xl">
        {t("auth.register.title")}
      </CardTitle>
      <p className="mb-4 text-sm text-muted-foreground">
        {t("auth.register.staffNote")}
      </p>

      <div className="mb-4 grid grid-cols-3 gap-2" role="group" aria-label={t("auth.register.accountType")}>
        {(["student", "citizen", "institute"] as const).map((mode) => (
          <button
            key={mode}
            type="button"
            data-testid={`reg-type-${mode}`}
            aria-pressed={regType === mode}
            onClick={() => {
              setRegType(mode);
              setClientErrors({});
            }}
            className={cn(
              "min-h-10 rounded-lg border px-2 text-xs font-medium transition-colors",
              regType === mode
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-card hover:border-primary/50",
            )}
          >
            {t(`auth.register.types.${mode}`)}
          </button>
        ))}
      </div>

      {regType === "institute" && (
        <p className="mb-4 rounded-md border border-primary/30 bg-primary-soft/50 p-3 text-xs text-foreground">
          {t("auth.register.institutePendingNote")}
        </p>
      )}

      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <div className="space-y-1">
          <Label htmlFor="full_name">
            {regType === "institute" ? t("auth.register.contactPerson") : t("auth.fullName")}
          </Label>
          <Input
            id="full_name"
            autoComplete="name"
            required
            aria-invalid={Boolean(clientErrors.full_name) || undefined}
            value={form.full_name}
            onChange={update("full_name")}
          />
          {clientErrors.full_name && (
            <p role="alert" className="text-sm text-fail">{clientErrors.full_name}</p>
          )}
        </div>
        <div className="space-y-1">
          <Label htmlFor="email">{t("auth.email")}</Label>
          <Input
            id="email"
            type="email"
            autoComplete="email"
            required
            aria-invalid={Boolean(clientErrors.email) || undefined}
            value={form.email}
            onChange={update("email")}
          />
          {clientErrors.email && (
            <p role="alert" className="text-sm text-fail">{clientErrors.email}</p>
          )}
        </div>
        <div className="space-y-1">
          <Label htmlFor="password">{t("auth.password")}</Label>
          <Input
            id="password"
            type="password"
            autoComplete="new-password"
            minLength={8}
            required
            aria-invalid={Boolean(clientErrors.password) || undefined}
            aria-describedby="password-hint"
            value={form.password}
            onChange={update("password")}
          />
          {clientErrors.password && (
            <p role="alert" className="text-sm text-fail">{clientErrors.password}</p>
          )}
          <p id="password-hint" className="text-sm text-muted-foreground">
            {t("auth.register.passwordHint")}
          </p>
        </div>

        {regType === "institute" && (
          <div className="space-y-3 rounded-lg border border-border bg-muted/30 p-3.5">
            <div className="space-y-1">
              <Label htmlFor="institute_name">{t("adminColleges.name")}</Label>
              <Input
                id="institute_name"
                value={form.institute_name}
                onChange={update("institute_name")}
                aria-invalid={Boolean(clientErrors.institute_name) || undefined}
              />
              {clientErrors.institute_name && (
                <p role="alert" className="text-sm text-fail">{clientErrors.institute_name}</p>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="institute_code">{t("adminColleges.code")}</Label>
                <Input
                  id="institute_code"
                  value={form.institute_code}
                  onChange={update("institute_code")}
                  aria-invalid={Boolean(clientErrors.institute_code) || undefined}
                />
                {clientErrors.institute_code && (
                  <p role="alert" className="text-sm text-fail">{clientErrors.institute_code}</p>
                )}
              </div>
              <div className="space-y-1">
                <Label htmlFor="district">{t("adminColleges.district")}</Label>
                <Input
                  id="district"
                  value={form.district}
                  onChange={update("district")}
                  aria-invalid={Boolean(clientErrors.district) || undefined}
                />
                {clientErrors.district && (
                  <p role="alert" className="text-sm text-fail">{clientErrors.district}</p>
                )}
              </div>
            </div>
            <div className="space-y-1">
              <Label htmlFor="address">{t("auth.register.address")}</Label>
              <Input
                id="address"
                value={form.address}
                onChange={update("address")}
                aria-invalid={Boolean(clientErrors.address) || undefined}
              />
              {clientErrors.address && (
                <p role="alert" className="text-sm text-fail">{clientErrors.address}</p>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="contact_phone">{t("auth.register.contactPhone")}</Label>
                <Input
                  id="contact_phone"
                  value={form.contact_phone}
                  onChange={update("contact_phone")}
                  aria-invalid={Boolean(clientErrors.contact_phone) || undefined}
                />
                {clientErrors.contact_phone && (
                  <p role="alert" className="text-sm text-fail">{clientErrors.contact_phone}</p>
                )}
              </div>
              <div className="space-y-1">
                <Label htmlFor="registration_number">{t("auth.register.registrationNumber")}</Label>
                <Input
                  id="registration_number"
                  value={form.registration_number}
                  onChange={update("registration_number")}
                />
              </div>
            </div>
          </div>
        )}

        <FormError error={activeError} />
        <Button type="submit" className="w-full" disabled={pending}>
          {pending ? t("common.loading") : t("auth.register.submit")}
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
