/**
 * Colleges and their admin accounts (super admin). A college-admin account sees its
 * dashboard only after it is linked here; one college per college admin.
 */
import { Building2, Link2, Trash2, Unlink } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";

import {
  type College,
  useColleges,
  useCreateCollege,
  useDeleteCollege,
  useLinkAdmin,
  useReviewCollege,
  useUsers,
} from "./api";

function LinkForm({ college, freeAdmins }: { college: College; freeAdmins: { id: number; label: string }[] }) {
  const { t } = useTranslation();
  const link = useLinkAdmin();
  const [userId, setUserId] = useState("");
  return (
    <div className="space-y-2">
      <ul className="flex flex-wrap gap-2">
        {college.admins.length === 0 && <li className="text-sm text-warn">{t("adminColleges.noAdmin")}</li>}
        {college.admins.map((a) => (
          <li key={a.id} className="flex items-center gap-2 rounded-full border border-border bg-background py-1 pl-3 pr-1 text-sm">
            {a.full_name} · {a.email}
            <button
              type="button"
              className="rounded-full p-1.5 text-fail hover:bg-fail-soft"
              aria-label={t("adminColleges.unlink", { name: a.full_name })}
              onClick={() => {
                if (window.confirm(t("adminColleges.unlinkConfirm", { name: a.full_name, college: college.name })))
                  link.mutate({ institutionId: college.id, userId: a.id, unlink: true });
              }}
            >
              <Unlink aria-hidden="true" className="h-4 w-4" />
            </button>
          </li>
        ))}
      </ul>
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (userId) link.mutate({ institutionId: college.id, userId: Number(userId) }, { onSuccess: () => setUserId("") });
        }}
      >
        <label className="text-sm">
          <span className="block text-muted-foreground">{t("adminColleges.linkLabel")}</span>
          <select
            className="min-h-11 rounded-md border border-border bg-background px-2"
            value={userId}
            onChange={(e) => setUserId(e.target.value)}
          >
            <option value="">{freeAdmins.length ? t("adminColleges.pick") : t("adminColleges.noFreeAdmins")}</option>
            {freeAdmins.map((u) => (
              <option key={u.id} value={u.id}>
                {u.label}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" variant="outline" disabled={!userId || link.isPending}>
          <Link2 aria-hidden="true" className="h-4 w-4" />
          {t("adminColleges.link")}
        </Button>
      </form>
      <FormError error={link.error} />
    </div>
  );
}

export function CollegesPanel() {
  const { t } = useTranslation();
  const colleges = useColleges();
  const users = useUsers();
  const create = useCreateCollege();
  const remove = useDeleteCollege();
  const review = useReviewCollege();
  const [form, setForm] = useState({ name: "", code: "", district: "" });
  const [touched, setTouched] = useState(false);

  const linked = new Set((colleges.data ?? []).flatMap((c) => c.admins.map((a) => a.id)));
  const freeAdmins = (users.data ?? [])
    .filter((u) => u.role === "institute_admin" && !linked.has(u.id))
    .map((u) => ({ id: u.id, label: `${u.full_name} · ${u.email}` }));

  const errors = { name: form.name.trim().length < 3, code: !/^[A-Z0-9_-]{2,40}$/.test(form.code) };
  function onSubmit(e: FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (errors.name || errors.code) return;
    create.mutate(
      { name: form.name.trim(), code: form.code, district: form.district.trim() || null },
      {
        onSuccess: () => {
          setForm({ name: "", code: "", district: "" });
          setTouched(false);
        },
      },
    );
  }

  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="space-y-4 xl:col-span-2">
        <h2 className="text-lg font-semibold">{t("adminColleges.title", { count: colleges.data?.length ?? 0 })}</h2>
        {colleges.isLoading && <p aria-busy="true">{t("common.loading")}</p>}
        <FormError error={colleges.error ?? users.error ?? remove.error} />
        {colleges.data?.length === 0 && <Card className="text-muted-foreground">{t("adminColleges.none")}</Card>}
        {colleges.data?.map((c) => (
          <Card key={c.id} className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Building2 aria-hidden="true" className="h-5 w-5 text-primary" />
              <h3 className="font-semibold">{c.name}</h3>
              <span className="rounded-full bg-muted px-2 py-0.5 text-xs">{c.code}</span>
              {c.status && (
                <span
                  data-testid={`college-status-${c.id}`}
                  className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                    c.status === "approved"
                      ? "bg-ok-soft text-ok"
                      : c.status === "rejected"
                        ? "bg-fail-soft text-fail"
                        : "bg-warn-soft text-warn"
                  }`}
                >
                  {t(`adminColleges.status.${c.status}`, c.status)}
                </span>
              )}
              {c.district && <span className="text-sm text-muted-foreground">{c.district}</span>}
              <span className="ml-auto text-sm text-muted-foreground">{t("adminColleges.students", { count: c.students })}</span>
              <Button
                type="button"
                variant="ghost"
                disabled={remove.isPending}
                aria-label={`Remove college ${c.name}`}
                data-testid={`remove-college-${c.id}`}
                className="min-h-8 px-2 text-xs text-fail hover:bg-fail-soft hover:text-fail"
                onClick={() => {
                  if (window.confirm(`Remove college ${c.name} (${c.code})? All college memberships and invites will be deleted.`)) {
                    remove.mutate(c.id);
                  }
                }}
              >
                <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
                Remove
              </Button>
            </div>
            {(c.address || c.contact_phone || c.registration_number) && (
              <p className="text-xs text-muted-foreground">
                {[c.address, c.contact_phone, c.registration_number].filter(Boolean).join(" · ")}
              </p>
            )}
            {c.status && c.status !== "approved" && (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="default"
                  className="min-h-9 px-3 text-xs"
                  disabled={review.isPending}
                  data-testid={`approve-college-${c.id}`}
                  onClick={() => review.mutate({ institutionId: c.id, decision: "approved" })}
                >
                  {t("adminColleges.approve")}
                </Button>
                {c.status === "pending" && (
                  <Button
                    type="button"
                    variant="danger"
                    className="min-h-9 px-3 text-xs"
                    disabled={review.isPending}
                    data-testid={`reject-college-${c.id}`}
                    onClick={() => review.mutate({ institutionId: c.id, decision: "rejected", note: "Rejected by admin" })}
                  >
                    {t("adminColleges.reject")}
                  </Button>
                )}
              </div>
            )}
            <LinkForm college={c} freeAdmins={freeAdmins} />
          </Card>
        ))}
      </div>
      <Card>
        <h2 className="text-lg font-semibold">{t("adminColleges.createTitle")}</h2>
        <p className="mb-4 text-sm text-muted-foreground">{t("adminColleges.createHelp")}</p>
        <form className="space-y-3" onSubmit={onSubmit} noValidate>
          <div className="space-y-1">
            <Label htmlFor="college-name">{t("adminColleges.name")}</Label>
            <Input id="college-name" aria-invalid={touched && errors.name} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            {touched && errors.name && <p className="text-sm text-fail">{t("adminColleges.invalidName")}</p>}
          </div>
          <div className="space-y-1">
            <Label htmlFor="college-code">{t("adminColleges.code")}</Label>
            <Input
              id="college-code"
              aria-invalid={touched && errors.code}
              aria-describedby="college-code-hint"
              value={form.code}
              onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
            />
            <p id="college-code-hint" className={touched && errors.code ? "text-sm text-fail" : "text-xs text-muted-foreground"}>
              {t("adminColleges.codeHint")}
            </p>
          </div>
          <div className="space-y-1">
            <Label htmlFor="college-district">{t("adminColleges.district")}</Label>
            <Input id="college-district" value={form.district} onChange={(e) => setForm({ ...form, district: e.target.value })} />
          </div>
          <FormError error={create.error} />
          <Button type="submit" className="w-full" disabled={create.isPending}>
            {t("adminColleges.create")}
          </Button>
        </form>
      </Card>
    </div>
  );
}
