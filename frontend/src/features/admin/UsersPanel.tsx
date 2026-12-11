/**
 * Users and roles (super admin). Lists every account with search + role filter and
 * creates staff or student accounts through POST /api/admin/users (audited).
 * Self-registration stays students-only; this is how staff accounts are made.
 */
import { Search, Trash2, UserPlus } from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import type { Role } from "@/api/client";
import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { useSession } from "@/features/auth/hooks";

import { type NewUser, useCreateUser, useDeleteUser, useUsers } from "./api";

// No "reviewer" or "operator": those logins are retired.
const ROLES: Role[] = ["student", "institute_admin", "super_admin"];
const EMPTY: NewUser = { full_name: "", email: "", password: "", role: "institute_admin", preferred_language: "en" };

export function UsersPanel() {
  const { t } = useTranslation();
  const session = useSession();
  const users = useUsers();
  const create = useCreateUser();
  const remove = useDeleteUser();
  const [query, setQuery] = useState("");
  const [role, setRole] = useState<Role | "all">("all");
  const [form, setForm] = useState<NewUser>(EMPTY);
  const [touched, setTouched] = useState(false);
  const [created, setCreated] = useState<string | null>(null);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (users.data ?? []).filter(
      (u) =>
        (role === "all" || u.role === role) &&
        (!q || u.email.toLowerCase().includes(q) || u.full_name.toLowerCase().includes(q)),
    );
  }, [users.data, query, role]);

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const u of users.data ?? []) c[u.role] = (c[u.role] ?? 0) + 1;
    return c;
  }, [users.data]);

  const errors = {
    full_name: form.full_name.trim().length < 2,
    email: !/^\S+@\S+\.\S+$/.test(form.email),
    password: form.password.length < 8,
  };

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    setTouched(true);
    setCreated(null);
    if (Object.values(errors).some(Boolean)) return;
    create.mutate(form, {
      onSuccess: (u) => {
        setCreated(u.email);
        setForm(EMPTY);
        setTouched(false);
      },
    });
  }

  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card className="p-0 xl:col-span-2">
        <div className="flex flex-wrap items-center gap-3 border-b border-border p-4">
          <h2 className="mr-auto text-lg font-semibold">{t("adminUsers.title", { count: users.data?.length ?? 0 })}</h2>
          <label className="relative">
            <span className="sr-only">{t("adminUsers.search")}</span>
            <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-muted-foreground" />
            <Input className="pl-9" placeholder={t("adminUsers.search")} value={query} onChange={(e) => setQuery(e.target.value)} />
          </label>
          <select
            aria-label={t("adminUsers.roleFilter")}
            className="min-h-11 rounded-md border border-border bg-background px-2"
            value={role}
            onChange={(e) => setRole(e.target.value as Role | "all")}
          >
            <option value="all">{t("adminUsers.allRoles")}</option>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {t(`roles.${r}`)} ({counts[r] ?? 0})
              </option>
            ))}
          </select>
        </div>
        {users.isLoading && <p className="p-4" aria-busy="true">{t("common.loading")}</p>}
        <FormError error={users.error ?? remove.error} />
        <div className="max-h-[28rem] overflow-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t("auth.fullName")}</th>
                <th>{t("auth.email")}</th>
                <th>{t("adminUsers.role")}</th>
                <th>{t("adminUsers.language")}</th>
                <th>{t("common.actions", "Actions")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => {
                const isSelf = session.data?.id === u.id;
                return (
                  <tr key={u.id}>
                    <td className="font-medium">{u.full_name}</td>
                    <td className="whitespace-nowrap">{u.email}</td>
                    <td>
                      <span className="rounded-full bg-primary-soft px-2 py-0.5 text-xs font-semibold text-primary">
                        {t(`roles.${u.role}`, u.role)}
                      </span>
                    </td>
                    <td>{u.preferred_language}</td>
                    <td>
                      <Button
                        type="button"
                        variant="ghost"
                        disabled={isSelf || remove.isPending}
                        aria-label={`Remove ${u.email}`}
                        data-testid={`remove-user-${u.id}`}
                        className="min-h-8 px-2 text-xs text-fail hover:bg-fail-soft hover:text-fail"
                        onClick={() => {
                          if (window.confirm(`Remove user ${u.full_name} (${u.email})? This cannot be undone.`)) {
                            remove.mutate(u.id);
                          }
                        }}
                      >
                        <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
                        Remove
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {users.data && rows.length === 0 && <p className="p-4 text-muted-foreground">{t("adminUsers.none")}</p>}
        </div>
      </Card>

      <Card>
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <UserPlus aria-hidden="true" className="h-5 w-5 text-primary" />
          {t("adminUsers.createTitle")}
        </h2>
        <p className="mb-4 text-sm text-muted-foreground">{t("adminUsers.createHelp")}</p>
        <form className="space-y-3" onSubmit={onSubmit} noValidate>
          {(
            [
              ["full_name", "text", "auth.fullName"],
              ["email", "email", "auth.email"],
              ["password", "password", "auth.password"],
            ] as const
          ).map(([key, type, label]) => (
            <div key={key} className="space-y-1">
              <Label htmlFor={`new-${key}`}>{t(label)}</Label>
              <Input
                id={`new-${key}`}
                type={type}
                autoComplete={key === "password" ? "new-password" : "off"}
                aria-invalid={touched && errors[key]}
                value={form[key]}
                onChange={(e) => setForm({ ...form, [key]: e.target.value })}
              />
              {touched && errors[key] && <p className="text-sm text-fail">{t(`adminUsers.invalid.${key}`)}</p>}
            </div>
          ))}
          <div className="space-y-1">
            <Label htmlFor="new-role">{t("adminUsers.role")}</Label>
            <select
              id="new-role"
              className="min-h-11 w-full rounded-md border border-border bg-background px-2"
              value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value as Role })}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {t(`roles.${r}`)}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="new-lang">{t("adminUsers.language")}</Label>
            <select
              id="new-lang"
              className="min-h-11 w-full rounded-md border border-border bg-background px-2"
              value={form.preferred_language}
              onChange={(e) => setForm({ ...form, preferred_language: e.target.value as NewUser["preferred_language"] })}
            >
              <option value="en">English</option>
              <option value="mr">मराठी</option>
              <option value="hi">हिन्दी</option>
            </select>
          </div>
          <FormError error={create.error} />
          {created && (
            <p role="status" className="rounded-md bg-ok-soft p-3 text-sm text-ok">
              {t("adminUsers.created", { email: created })}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={create.isPending}>
            {t("adminUsers.create")}
          </Button>
        </form>
      </Card>
    </div>
  );
}
