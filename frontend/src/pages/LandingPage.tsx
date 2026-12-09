/**
 * Public entry point ("/" when signed out). Explains what the platform does, who uses
 * it and how each role gets access. Every button leads to a real page:
 * students can register; staff accounts are created by the administrator, so staff
 * only sign in (POST /api/auth/register is students-only on the backend too).
 */
import {
  ArrowRight,
  ClipboardCheck,
  FileSearch,
  FileStack,
  GraduationCap,
  ListChecks,
  Lock,
  type LucideIcon,
  Scale,
  Settings,
  ShieldCheck,
  Store,
  UserRound,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { LinkButton } from "@/components/ui/button";

const STEPS: { icon: LucideIcon; key: string }[] = [
  { icon: FileStack, key: "upload" },
  { icon: FileSearch, key: "check" },
  { icon: ListChecks, key: "results" },
  { icon: ArrowRight, key: "apply" },
];

const ROLES: { icon: LucideIcon; key: string; selfRegister: boolean }[] = [
  { icon: UserRound, key: "student", selfRegister: true },
  { icon: GraduationCap, key: "institute", selfRegister: false },
  { icon: Store, key: "operator", selfRegister: false },
  { icon: ClipboardCheck, key: "reviewer", selfRegister: false },
  { icon: Settings, key: "admin", selfRegister: false },
];

const PRINCIPLES: { icon: LucideIcon; key: string }[] = [
  { icon: Scale, key: "rules" },
  { icon: ShieldCheck, key: "human" },
  { icon: Lock, key: "privacy" },
];

export function LandingPage() {
  const { t } = useTranslation();
  return (
    <div>
      <section className="bg-sidebar text-white">
        <div className="mx-auto grid max-w-6xl gap-10 px-4 py-14 lg:grid-cols-[1.4fr_1fr] lg:py-20">
          <div>
            <p className="mb-3 inline-block rounded-full bg-white/10 px-3 py-1 text-sm">
              {t("landing.badge")}
            </p>
            <h1 className="text-3xl font-bold leading-tight sm:text-5xl">
              {t("landing.title")}
            </h1>
            <p className="mt-4 max-w-2xl text-lg text-white/80">
              {t("landing.subtitle")}
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <LinkButton to="/register" variant="accent" className="px-6">
                {t("landing.ctaRegister")}
                <ArrowRight aria-hidden="true" className="h-4 w-4" />
              </LinkButton>
              <LinkButton
                to="/login"
                variant="outline"
                className="border-white/40 bg-transparent px-6 text-white hover:bg-white/10"
              >
                {t("landing.ctaLogin")}
              </LinkButton>
            </div>
          </div>
          <div className="rounded-2xl bg-white/5 p-6 ring-1 ring-white/10">
            <p className="eyebrow !text-white/60">
              {t("landing.problemTitle")}
            </p>
            <ul className="mt-3 space-y-3">
              {(["fy", "validity", "name"] as const).map((k) => (
                <li key={k} className="flex gap-3">
                  <span
                    className="mt-1 h-2 w-2 shrink-0 rounded-full bg-accent"
                    aria-hidden="true"
                  />
                  <span className="text-white/90">
                    {t(`landing.problem.${k}`)}
                  </span>
                </li>
              ))}
            </ul>
            <p className="mt-4 text-sm text-white/70">
              {t("landing.problemFix")}
            </p>
          </div>
        </div>
      </section>

      <section
        className="mx-auto max-w-6xl px-4 py-12"
        aria-labelledby="how-title"
      >
        <h2 id="how-title" className="text-2xl font-bold">
          {t("landing.howTitle")}
        </h2>
        <ol className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((step, i) => (
            <li
              key={step.key}
              className="rounded-xl border border-border bg-card p-5"
            >
              <div className="flex items-center gap-3">
                <span className="flex h-9 w-9 items-center justify-center rounded-full bg-primary text-sm font-bold text-primary-foreground">
                  {i + 1}
                </span>
                <step.icon
                  aria-hidden="true"
                  className="h-5 w-5 text-primary"
                />
              </div>
              <h3 className="mt-3 font-semibold">
                {t(`landing.steps.${step.key}.title`)}
              </h3>
              <p className="mt-1 text-sm text-muted-foreground">
                {t(`landing.steps.${step.key}.text`)}
              </p>
            </li>
          ))}
        </ol>
      </section>

      <section
        className="border-y border-border bg-card"
        aria-labelledby="roles-title"
      >
        <div className="mx-auto max-w-6xl px-4 py-12">
          <h2 id="roles-title" className="text-2xl font-bold">
            {t("landing.rolesTitle")}
          </h2>
          <p className="mt-1 text-muted-foreground">
            {t("landing.rolesIntro")}
          </p>
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {ROLES.map((role) => (
              <article
                key={role.key}
                className="flex flex-col rounded-xl border border-border bg-background p-5"
              >
                <role.icon
                  aria-hidden="true"
                  className="h-6 w-6 text-primary"
                />
                <h3 className="mt-3 font-semibold">
                  {t(`landing.roles.${role.key}.title`)}
                </h3>
                <p className="mt-1 flex-1 text-sm text-muted-foreground">
                  {t(`landing.roles.${role.key}.text`)}
                </p>
                <p className="mt-3 text-xs font-medium text-muted-foreground">
                  {role.selfRegister
                    ? t("landing.accessSelf")
                    : t("landing.accessAdmin")}
                </p>
                <Link
                  to={role.selfRegister ? "/register" : "/login"}
                  className="mt-2 inline-flex min-h-11 items-center gap-1 font-medium text-primary hover:underline"
                >
                  {role.selfRegister
                    ? t("landing.ctaRegister")
                    : t("landing.ctaLogin")}
                  <ArrowRight aria-hidden="true" className="h-4 w-4" />
                </Link>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section
        className="mx-auto max-w-6xl px-4 py-12"
        aria-labelledby="trust-title"
      >
        <h2 id="trust-title" className="text-2xl font-bold">
          {t("landing.trustTitle")}
        </h2>
        <div className="mt-6 grid gap-4 md:grid-cols-3">
          {PRINCIPLES.map((p) => (
            <div
              key={p.key}
              className="rounded-xl border border-border bg-card p-5"
            >
              <p.icon aria-hidden="true" className="h-6 w-6 text-accent" />
              <h3 className="mt-3 font-semibold">
                {t(`landing.trust.${p.key}.title`)}
              </h3>
              <p className="mt-1 text-sm text-muted-foreground">
                {t(`landing.trust.${p.key}.text`)}
              </p>
            </div>
          ))}
        </div>
        <p className="mt-6 rounded-lg bg-accent-soft p-4 text-sm">
          {t("landing.notGov")}
        </p>
      </section>
    </div>
  );
}
