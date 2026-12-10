import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import {
  AlertTriangle,
  ArrowRight,
  Award,
  BookOpen,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ClipboardCheck,
  FileCheck2,
  FileSearch,
  GraduationCap,
  HeartHandshake,
  HelpCircle,
  Home,
  Lock,
  Scale,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Upload,
  UserCheck,
  Users,
} from "lucide-react";

type BrowseTab = "categories" | "roles" | "checks";

const CATEGORY_ITEMS = [
  { key: "c1", icon: BookOpen, color: "text-emerald-700 bg-emerald-50 border-emerald-200" },
  { key: "c2", icon: Award, color: "text-amber-700 bg-amber-50 border-amber-200" },
  { key: "c3", icon: Home, color: "text-sky-700 bg-sky-50 border-sky-200" },
  { key: "c4", icon: HeartHandshake, color: "text-violet-700 bg-violet-50 border-violet-200" },
] as const;

const HIGHLIGHT_TILES = [
  { key: "m1", icon: GraduationCap, color: "text-emerald-700 bg-emerald-50 border-emerald-200" },
  { key: "m2", icon: Users, color: "text-blue-700 bg-blue-50 border-blue-200" },
  { key: "m3", icon: Scale, color: "text-orange-700 bg-orange-50 border-orange-200" },
  { key: "m4", icon: Lock, color: "text-teal-700 bg-teal-50 border-teal-200" },
] as const;

const STEP_ITEMS = [
  { key: "upload", num: "01", icon: Upload },
  { key: "check", num: "02", icon: FileSearch },
  { key: "results", num: "03", icon: ClipboardCheck },
  { key: "apply", num: "04", icon: FileCheck2 },
] as const;

const ROLE_ITEMS = [
  { key: "student", icon: GraduationCap, selfRegister: true },
  { key: "institute", icon: Building2, selfRegister: false },
  { key: "operator", icon: Users, selfRegister: false },
  { key: "reviewer", icon: UserCheck, selfRegister: false },
  { key: "admin", icon: ShieldCheck, selfRegister: false },
] as const;

const PROBLEM_ITEMS = ["fy", "validity", "name"] as const;
const FAQ_KEYS = ["q1", "q2", "q3", "q4", "q5"] as const;
const TRUST_ITEMS = [
  { key: "rules", icon: Scale },
  { key: "human", icon: UserCheck },
  { key: "privacy", icon: Lock },
] as const;

const EASE = [0.22, 1, 0.36, 1] as const;

export function LandingPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const reduceMotion = useReducedMotion();
  const [query, setQuery] = useState("");
  const [activeTab, setActiveTab] = useState<BrowseTab>("categories");
  const [openFaq, setOpenFaq] = useState<string>("q1");

  const handleSearch = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    navigate(trimmed ? `/register?q=${encodeURIComponent(trimmed)}` : "/register");
  };

  const itemMotion = (idx = 0, axis: "y" | "x" = "y", dist = 28) =>
    reduceMotion
      ? {}
      : {
          initial: axis === "y" ? { opacity: 0.15, y: dist, scale: 0.95 } : { opacity: 0.15, x: dist },
          whileInView: axis === "y" ? { opacity: 1, y: 0, scale: 1 } : { opacity: 1, x: 0 },
          viewport: { once: true, amount: 0.12 },
          transition: { duration: 0.5, delay: idx * 0.07, ease: EASE },
        };

  const hoverLift = reduceMotion ? undefined : { y: -6, scale: 1.025 };

  return (
    <div className="bg-white text-[#1E293B]">
      {/* 1. HERO BANNER */}
      <section className="relative overflow-hidden bg-gradient-to-br from-white via-[#F8FAFC] to-[#ECFDF5] pb-16 pt-8 md:min-h-[540px] md:pb-20 md:pt-12">
        <svg
          aria-hidden="true"
          viewBox="0 0 1440 160"
          className="pointer-events-none absolute bottom-6 left-0 w-full text-slate-200/45"
          preserveAspectRatio="none"
        >
          <path
            fill="currentColor"
            d="M0,160 L0,115 L45,115 L45,85 L85,85 L85,115 L125,115 L125,65 L175,65 L175,115 L220,115 L220,95 L265,95 L265,120 L330,120 L330,50 L385,50 L385,120 L435,120 L435,88 L495,88 L495,125 L560,125 L560,72 L615,72 L615,125 L700,125 L700,160 Z"
          />
        </svg>

        <motion.div
          aria-hidden="true"
          animate={reduceMotion ? undefined : { scale: [1, 1.02, 1] }}
          transition={{ duration: 8, repeat: Infinity, ease: "easeInOut" }}
          className="pointer-events-none absolute -right-28 -top-16 hidden h-[560px] w-[54%] rounded-l-full border-[18px] border-[#FED7AA]/40 bg-gradient-to-br from-[#FDBA74] via-[#FB923C] to-[#EA580C] lg:block"
        >
          <div className="absolute right-10 top-12 h-40 w-40 bg-[radial-gradient(rgba(255,255,255,0.28)_1.5px,transparent_1.5px)] [background-size:10px_10px]" />
        </motion.div>

        <svg
          aria-hidden="true"
          viewBox="0 0 1440 84"
          className="pointer-events-none absolute bottom-0 left-0 z-10 h-12 w-full text-[#DCFCE7] md:h-16"
          preserveAspectRatio="none"
        >
          <path
            fill="currentColor"
            d="M0,44 C260,12 520,74 880,38 C1140,12 1320,38 1440,22 L1440,84 L0,84 Z"
          />
        </svg>

        <div className="relative z-20 mx-auto grid max-w-7xl items-center gap-8 px-4 lg:grid-cols-12">
          {/* Left Copy & CTA */}
          <div className="lg:col-span-5">
            <motion.span
              initial={reduceMotion ? false : { opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.35, ease: EASE }}
              className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-[#15803D]"
            >
              <Sparkles aria-hidden="true" className="h-3.5 w-3.5" />
              {t("landing.badge")}
            </motion.span>

            <motion.h1
              initial={reduceMotion ? false : { opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, delay: 0.08, ease: EASE }}
              className="mt-4 text-3xl font-extrabold leading-[1.16] tracking-tight text-[#0F172A] sm:text-4xl lg:text-[2.75rem]"
            >
              <span className="bg-gradient-to-r from-[#1D4ED8] via-[#15803D] to-[#EA580C] bg-clip-text text-transparent">
                {t("landing.title")}
              </span>
            </motion.h1>

            <motion.p
              initial={reduceMotion ? false : { opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, delay: 0.16, ease: EASE }}
              className="mt-4 max-w-lg text-base leading-relaxed text-slate-600"
            >
              {t("landing.subtitle")}
            </motion.p>

            <form
              onSubmit={handleSearch}
              className="mt-5 flex items-center rounded-xl border border-slate-200 bg-white p-1.5 shadow-sm md:hidden"
            >
              <Search aria-hidden="true" className="ml-2 h-4 w-4 shrink-0 text-slate-400" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t("landing.myscheme.searchPlaceholder")}
                aria-label={t("landing.myscheme.searchPlaceholder")}
                className="min-w-0 flex-1 bg-transparent px-2.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
              />
              <button
                type="submit"
                className="inline-flex min-h-9 shrink-0 items-center rounded-lg bg-[#15803D] px-3 text-xs font-semibold text-white"
              >
                {t("landing.myscheme.searchCta")}
              </button>
            </form>

            <motion.div
              initial={reduceMotion ? false : { opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, delay: 0.24, ease: EASE }}
              className="mt-6 flex flex-wrap items-center gap-3"
            >
              <Link
                to="/register"
                className="inline-flex min-h-12 items-center gap-3 rounded-xl bg-gradient-to-r from-[#EA580C] to-[#F97316] py-2 pl-5 pr-2 text-sm font-bold text-white shadow-md transition-all hover:-translate-y-0.5 hover:shadow-lg"
              >
                <span>{t("landing.ctaRegister")}</span>
                <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-white text-[#EA580C]">
                  <ArrowRight aria-hidden="true" className="h-4 w-4" />
                </span>
              </Link>
              <Link
                to="/login"
                className="inline-flex min-h-12 items-center gap-2 rounded-xl border border-slate-300 bg-white/95 px-5 py-2.5 text-sm font-semibold text-slate-800 transition-colors hover:border-[#15803D] hover:text-[#15803D]"
              >
                {t("landing.ctaLogin")}
              </Link>
            </motion.div>
          </div>

          {/* Center Floating Flight Path */}
          <div className="relative hidden h-80 lg:col-span-2 lg:flex lg:flex-col lg:items-center lg:justify-between lg:py-4">
            <svg
              aria-hidden="true"
              viewBox="0 0 120 300"
              className="pointer-events-none absolute inset-0 h-full w-full text-slate-400/70"
              fill="none"
            >
              <path
                d="M95,18 C30,55 95,120 45,180 C15,215 80,255 30,285"
                stroke="currentColor"
                strokeWidth="1.75"
                strokeDasharray="5 5"
              />
            </svg>
            <motion.div
              animate={reduceMotion ? undefined : { y: [0, -5, 0], x: [0, 3, 0] }}
              transition={{ duration: 3, repeat: Infinity, ease: "easeInOut" }}
              className="relative z-10 ml-12 flex h-9 w-9 items-center justify-center rounded-full bg-white text-[#15803D] shadow-md"
            >
              <Send aria-hidden="true" className="h-4 w-4" />
            </motion.div>
            {[
              { icon: HeartHandshake, color: "text-emerald-600", shift: "-ml-6" },
              { icon: GraduationCap, color: "text-blue-600", shift: "ml-4" },
              { icon: Award, color: "text-orange-500", shift: "-ml-4" },
              { icon: Home, color: "text-sky-600", shift: "ml-6" },
            ].map(({ icon: Icon, color, shift }, i) => (
              <motion.div
                key={i}
                animate={reduceMotion ? undefined : { y: [0, i % 2 === 0 ? -5 : 5, 0] }}
                transition={{ duration: 3.4 + i * 0.4, repeat: Infinity, ease: "easeInOut" }}
                whileHover={reduceMotion ? undefined : { scale: 1.12, rotate: 4 }}
                className={`relative z-10 flex h-11 w-11 items-center justify-center rounded-xl border border-slate-100 bg-white shadow-md ${shift}`}
              >
                <Icon aria-hidden="true" className={`h-5 w-5 ${color}`} />
              </motion.div>
            ))}
          </div>

          {/* Right Smartphone UI + Real Student Portrait */}
          <motion.div
            initial={reduceMotion ? false : { opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.15, ease: EASE }}
            className="lg:col-span-5"
          >
            <div className="relative mx-auto flex max-w-lg items-end justify-center">
              <motion.div
                animate={reduceMotion ? undefined : { y: [0, -6, 0] }}
                transition={{ duration: 4.5, repeat: Infinity, ease: "easeInOut" }}
                className="relative z-10 w-52 shrink-0 rounded-[28px] border-[6px] border-slate-900 bg-white p-3 shadow-2xl sm:w-56"
              >
                <div className="mx-auto mb-2.5 h-2 w-14 rounded-full bg-slate-900" />
                <div className="relative overflow-hidden rounded-xl bg-gradient-to-r from-[#15803D] to-[#16A34A] p-2.5 text-white">
                  <div className="flex items-center justify-between">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-emerald-100">
                      {t("app.name")}
                    </p>
                    <span className="flex h-2 w-2 rounded-full bg-emerald-200">
                      <span className="h-2 w-2 animate-ping rounded-full bg-white opacity-80" />
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs font-extrabold">{t("landing.myscheme.m1")}</p>
                </div>

                <div className="mt-2.5 space-y-2">
                  {PROBLEM_ITEMS.map((itemKey, idx) => (
                    <motion.div
                      key={itemKey}
                      initial={reduceMotion ? false : { opacity: 0, x: -12 }}
                      animate={
                        reduceMotion
                          ? undefined
                          : {
                              opacity: 1,
                              x: 0,
                              borderColor: [
                                "rgba(253, 230, 138, 0.8)",
                                "rgba(234, 88, 12, 0.85)",
                                "rgba(253, 230, 138, 0.8)",
                              ],
                            }
                      }
                      transition={{
                        opacity: { delay: 0.25 + idx * 0.14, duration: 0.35 },
                        x: { delay: 0.25 + idx * 0.14, duration: 0.35 },
                        borderColor: { delay: 0.8 + idx * 0.9, duration: 2.2, repeat: Infinity, repeatDelay: 1.5 },
                      }}
                      className="flex items-start gap-1.5 rounded-lg border border-amber-200/80 bg-amber-50/70 p-2"
                    >
                      <AlertTriangle aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#C2540A]" />
                      <span className="line-clamp-2 text-[10px] font-medium leading-snug text-slate-800">
                        {t(`landing.problem.${itemKey}`)}
                      </span>
                    </motion.div>
                  ))}
                </div>

                <div className="mt-2.5 flex items-center gap-1.5 rounded-lg bg-emerald-50 px-2 py-1.5 text-[10px] font-bold text-[#15803D]">
                  <CheckCircle2 aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
                  <span>{t("landing.myscheme.m3")}</span>
                </div>
              </motion.div>

              <motion.div
                whileHover={reduceMotion ? undefined : { scale: 1.02 }}
                transition={{ duration: 0.25 }}
                className="relative z-20 -ml-8 overflow-hidden rounded-t-full border-4 border-white/85 bg-[#FED7AA] shadow-2xl"
              >
                <img
                  src="/images/hero-student.jpg"
                  alt={t("landing.visuals.docAlt")}
                  className="h-64 w-44 object-cover object-top sm:h-80 sm:w-56"
                />
              </motion.div>
            </div>
          </motion.div>
        </div>
      </section>

      {/* 2. HASHTAG + CTA + 3 MINT STAT CARDS */}
      <section className="mx-auto max-w-6xl px-4 py-10 text-center md:py-12">
        <motion.p
          {...itemMotion(0)}
          className="text-xs font-bold tracking-[0.18em] text-slate-500"
        >
          {t("landing.myscheme.hashtag")}
        </motion.p>

        <motion.div {...itemMotion(1)} className="mt-4">
          <Link
            to="/register"
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#15803D] px-6 py-2.5 text-sm font-bold text-white shadow-sm transition-all hover:-translate-y-0.5 hover:bg-[#166534] hover:shadow-md"
          >
            {t("landing.ctaRegister")}
            <ArrowRight aria-hidden="true" className="h-4 w-4" />
          </Link>
        </motion.div>

        <div className="mt-8 grid gap-4 sm:grid-cols-3">
          {[
            { value: t("landing.myscheme.stat1Value"), label: t("landing.myscheme.stat1Label") },
            { value: t("landing.myscheme.stat2Value"), label: t("landing.myscheme.stat2Label") },
            { value: t("landing.myscheme.stat3Value"), label: t("landing.myscheme.stat3Label") },
          ].map((stat, idx) => (
            <motion.div
              key={stat.label}
              {...itemMotion(idx)}
              whileHover={hoverLift}
              className="rounded-xl border border-emerald-200/80 bg-[#ECFDF5] px-6 py-5 transition-shadow hover:border-emerald-300 hover:shadow-md"
            >
              <div className="text-3xl font-extrabold tracking-tight text-[#0F172A]">
                {stat.value}
              </div>
              <div className="mt-1 text-sm font-medium text-slate-700">{stat.label}</div>
            </motion.div>
          ))}
        </div>
      </section>

      {/* 3. CATEGORIES / ROLES / DOCUMENT CHECKS GRID */}
      <section id="schemes" className="relative mx-auto max-w-6xl px-4 py-12 md:py-14">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute left-4 top-24 hidden h-24 w-24 bg-[radial-gradient(#cbd5e1_1.5px,transparent_1.5px)] [background-size:12px_12px] lg:block"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute bottom-8 right-4 hidden h-24 w-24 bg-[radial-gradient(#bbf7d0_1.5px,transparent_1.5px)] [background-size:12px_12px] lg:block"
        />

        <motion.div {...itemMotion(0)} className="flex flex-wrap justify-center gap-2">
          {(
            [
              { id: "categories", label: t("landing.myscheme.tabCategories") },
              { id: "roles", label: t("landing.myscheme.tabRoles") },
              { id: "checks", label: t("landing.myscheme.tabChecks") },
            ] as const
          ).map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`relative min-h-10 rounded-full px-4 py-1.5 text-xs font-bold transition-colors sm:text-sm ${
                  active
                    ? "text-white"
                    : "border border-slate-200 bg-white text-slate-700 hover:border-emerald-300 hover:text-[#15803D]"
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="browseTabPill"
                    transition={{ type: "spring", stiffness: 380, damping: 32 }}
                    className="absolute inset-0 rounded-full bg-[#15803D] shadow-xs"
                  />
                )}
                <span className="relative z-10">{tab.label}</span>
              </button>
            );
          })}
        </motion.div>

        <motion.div {...itemMotion(1)} className="mx-auto mt-6 max-w-2xl text-center">
          <h2 className="text-2xl font-extrabold tracking-tight text-[#0F172A] sm:text-3xl">
            {t("landing.coverage.heading")}
          </h2>
          <p className="mt-2 text-sm text-slate-600 sm:text-base">{t("landing.coverage.sub")}</p>
        </motion.div>

        <AnimatePresence mode="wait">
          {activeTab === "categories" && (
            <motion.div
              key="categories"
              initial={reduceMotion ? false : { opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduceMotion ? undefined : { opacity: 0, y: -8 }}
              transition={{ duration: 0.25, ease: EASE }}
              className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-4"
            >
              {CATEGORY_ITEMS.map(({ key, icon: Icon, color }, idx) => (
                <motion.div
                  key={key}
                  {...itemMotion(idx)}
                  whileHover={hoverLift}
                  className="group flex flex-col items-center rounded-2xl border border-slate-200/90 bg-white p-6 text-center transition-shadow hover:border-emerald-300 hover:shadow-md"
                >
                  <div
                    className={`flex h-12 w-12 items-center justify-center rounded-xl border transition-transform duration-200 group-hover:scale-110 ${color}`}
                  >
                    <Icon aria-hidden="true" className="h-6 w-6" />
                  </div>
                  <h3 className="mt-4 text-base font-bold text-[#0F172A]">
                    {t(`landing.coverage.${key}Title`)}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-slate-600">
                    {t(`landing.coverage.${key}Text`)}
                  </p>
                </motion.div>
              ))}
              {HIGHLIGHT_TILES.map(({ key, icon: Icon, color }, idx) => (
                <motion.div
                  key={key}
                  {...itemMotion(idx + 4)}
                  whileHover={hoverLift}
                  className="group flex flex-col items-center rounded-2xl border border-slate-200/80 bg-[#F8FAFC] p-5 text-center transition-all hover:border-emerald-300 hover:bg-white hover:shadow-sm"
                >
                  <div
                    className={`flex h-11 w-11 items-center justify-center rounded-xl border transition-transform duration-200 group-hover:scale-110 ${color}`}
                  >
                    <Icon aria-hidden="true" className="h-5 w-5" />
                  </div>
                  <p className="mt-3 text-sm font-bold text-[#0F172A]">
                    {t(`landing.myscheme.${key}`)}
                  </p>
                </motion.div>
              ))}
            </motion.div>
          )}

          {activeTab === "roles" && (
            <motion.div
              key="roles"
              initial={reduceMotion ? false : { opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduceMotion ? undefined : { opacity: 0, y: -8 }}
              transition={{ duration: 0.25, ease: EASE }}
              className="mt-8"
            >
              <p className="mb-6 text-center text-sm text-slate-600">{t("landing.rolesIntro")}</p>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
                {ROLE_ITEMS.map(({ key, icon: Icon, selfRegister }, idx) => (
                  <motion.div
                    key={key}
                    {...itemMotion(idx)}
                    whileHover={hoverLift}
                    className="group flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 transition-shadow hover:border-emerald-300 hover:shadow-md"
                  >
                    <div>
                      <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-50 text-[#15803D] transition-transform duration-200 group-hover:scale-110">
                        <Icon aria-hidden="true" className="h-5 w-5" />
                      </div>
                      <h3 className="mt-3 text-base font-bold text-[#0F172A]">
                        {t(`landing.roles.${key}.title`)}
                      </h3>
                      <p className="mt-2 text-xs leading-relaxed text-slate-600">
                        {t(`landing.roles.${key}.text`)}
                      </p>
                    </div>
                    <div className="mt-4 border-t border-slate-100 pt-3">
                      <span className="inline-block rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
                        {selfRegister ? t("landing.accessSelf") : t("landing.accessAdmin")}
                      </span>
                      <div className="mt-2.5">
                        <Link
                          to={selfRegister ? "/register" : "/login"}
                          className="inline-flex items-center gap-1 text-xs font-bold text-[#15803D] hover:underline"
                        >
                          {selfRegister ? t("landing.ctaRegister") : t("landing.ctaLogin")}
                          <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
                        </Link>
                      </div>
                    </div>
                  </motion.div>
                ))}
              </div>
            </motion.div>
          )}

          {activeTab === "checks" && (
            <motion.div
              key="checks"
              initial={reduceMotion ? false : { opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduceMotion ? undefined : { opacity: 0, y: -8 }}
              transition={{ duration: 0.25, ease: EASE }}
              className="mt-8 grid gap-4 md:grid-cols-3"
            >
              {PROBLEM_ITEMS.map((key, idx) => (
                <motion.div
                  key={key}
                  {...itemMotion(idx)}
                  whileHover={hoverLift}
                  className="flex items-start gap-3 rounded-2xl border border-red-200 bg-red-50/70 p-5"
                >
                  <AlertTriangle aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-[#B42318]" />
                  <p className="text-sm font-medium leading-relaxed text-slate-800">
                    {t(`landing.problem.${key}`)}
                  </p>
                </motion.div>
              ))}
            </motion.div>
          )}
        </AnimatePresence>
      </section>

      {/* 4. HOW IT WORKS */}
      <section
        id="how-it-works"
        className="relative overflow-hidden bg-[#F0FDF4] py-14 md:py-16"
      >
        <div className="mx-auto max-w-6xl px-4">
          <motion.div {...itemMotion(0)} className="text-center">
            <p className="text-xs font-bold uppercase tracking-wider text-[#15803D]">
              {t("landing.badge")}
            </p>
            <h2 className="mt-1.5 text-2xl font-extrabold tracking-tight text-[#0F172A] sm:text-3xl">
              {t("landing.howTitle")}
            </h2>
          </motion.div>

          <div className="mt-10 grid items-stretch gap-5 md:grid-cols-4">
            {STEP_ITEMS.map(({ key, num, icon: Icon }, idx) => (
              <div key={key} className="relative flex items-stretch">
                <motion.div
                  {...itemMotion(idx)}
                  whileHover={hoverLift}
                  className="group flex w-full flex-col rounded-2xl border border-emerald-100 bg-white p-6 text-center shadow-sm transition-shadow hover:border-emerald-300 hover:shadow-md"
                >
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl bg-emerald-50 text-[#15803D] transition-transform duration-200 group-hover:scale-110">
                    <Icon aria-hidden="true" className="h-6 w-6" />
                  </div>
                  <span className="mt-3 text-xs font-bold tracking-widest text-[#EA580C]">
                    {num}
                  </span>
                  <h3 className="mt-1 text-base font-bold text-[#0F172A]">
                    {t(`landing.steps.${key}.title`)}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-slate-600">
                    {t(`landing.steps.${key}.text`)}
                  </p>
                </motion.div>
                {idx < STEP_ITEMS.length - 1 && (
                  <motion.div
                    aria-hidden="true"
                    animate={reduceMotion ? undefined : { x: [0, 4, 0] }}
                    transition={{ duration: 1.8, repeat: Infinity, delay: idx * 0.25, ease: "easeInOut" }}
                    className="absolute -right-4 top-1/2 z-10 hidden -translate-y-1/2 text-emerald-500 md:block"
                  >
                    <ChevronRight className="h-6 w-6" />
                  </motion.div>
                )}
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 5. ABOUT & TRUST */}
      <section id="trust" className="mx-auto max-w-6xl px-4 py-14 md:py-16">
        <div className="grid items-center gap-10 lg:grid-cols-12">
          <div className="lg:col-span-6">
            <motion.span {...itemMotion(0)} className="inline-block text-sm font-bold text-[#15803D]">
              {t("landing.myscheme.aboutTitle")}
            </motion.span>
            <motion.h2
              {...itemMotion(1)}
              className="mt-1.5 text-2xl font-extrabold tracking-tight text-[#0F172A] sm:text-3xl"
            >
              {t("landing.trustTitle")}
            </motion.h2>
            <motion.p
              {...itemMotion(2)}
              className="mt-3 text-sm leading-relaxed text-slate-600 sm:text-base"
            >
              {t("landing.notGov")}
            </motion.p>

            <div className="mt-6 space-y-4">
              {TRUST_ITEMS.map(({ key, icon: Icon }, idx) => (
                <motion.div
                  key={key}
                  {...itemMotion(idx + 2, "x", -12)}
                  whileHover={reduceMotion ? undefined : { x: 4 }}
                  className="flex items-start gap-3 rounded-xl p-2 transition-colors hover:bg-emerald-50/50"
                >
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-emerald-50 text-[#15803D]">
                    <Icon aria-hidden="true" className="h-4 w-4" />
                  </div>
                  <div>
                    <h3 className="text-sm font-bold text-[#0F172A]">
                      {t(`landing.trust.${key}.title`)}
                    </h3>
                    <p className="mt-0.5 text-sm leading-relaxed text-slate-600">
                      {t(`landing.trust.${key}.text`)}
                    </p>
                  </div>
                </motion.div>
              ))}
            </div>

            <motion.div {...itemMotion(5)} className="mt-7">
              <Link
                to="/register"
                className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-emerald-600 px-4 py-2 text-sm font-bold text-[#15803D] transition-all hover:-translate-y-0.5 hover:bg-emerald-50"
              >
                {t("landing.myscheme.aboutMore")}
                <ArrowRight aria-hidden="true" className="h-4 w-4" />
              </Link>
            </motion.div>
          </div>

          <motion.div {...itemMotion(1)} whileHover={hoverLift} className="lg:col-span-6">
            <div className="group overflow-hidden rounded-2xl border border-emerald-200 bg-white shadow-[0_18px_42px_-12px_rgba(21,128,61,0.38)]">
              <img
                src="/images/civic-campus.jpg"
                alt={t("landing.visuals.campusAlt")}
                className="h-64 w-full object-cover transition-transform duration-500 group-hover:scale-105 sm:h-80"
              />
              <div className="border-t border-emerald-100 bg-emerald-50/70 px-5 py-3.5 text-xs font-medium text-slate-700">
                {t("landing.visuals.campusCaption")}
              </div>
            </div>
          </motion.div>
        </div>
      </section>

      {/* 6. FAQ */}
      <section id="faq" className="bg-[#F0FDF4] py-14 md:py-16">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-4 lg:grid-cols-12">
          <motion.div {...itemMotion(0)} className="lg:col-span-5">
            <div className="relative flex flex-col items-center justify-center overflow-hidden rounded-2xl border border-emerald-100 bg-white p-8 shadow-sm">
              <div
                aria-hidden="true"
                className="pointer-events-none absolute -right-8 -top-8 h-32 w-32 rounded-full bg-emerald-50"
              />
              <div
                aria-hidden="true"
                className="pointer-events-none absolute -bottom-8 -left-8 h-28 w-28 rounded-full bg-orange-50"
              />
              <motion.div
                animate={reduceMotion ? undefined : { scale: [1, 1.05, 1] }}
                transition={{ duration: 3.6, repeat: Infinity, ease: "easeInOut" }}
                className="relative flex h-28 w-28 items-center justify-center rounded-3xl bg-gradient-to-br from-[#15803D] to-[#16A34A] text-white shadow-lg shadow-emerald-600/20"
              >
                <HelpCircle aria-hidden="true" className="h-14 w-14 stroke-[2.2]" />
              </motion.div>
              <div className="relative mt-6 grid w-full grid-cols-2 gap-2.5 text-xs font-semibold text-slate-700">
                <motion.div
                  whileHover={hoverLift}
                  className="flex items-center gap-2 rounded-xl border border-emerald-100 bg-emerald-50/70 px-3 py-2.5"
                >
                  <Scale aria-hidden="true" className="h-4 w-4 shrink-0 text-[#15803D]" />
                  <span>{t("landing.myscheme.m3")}</span>
                </motion.div>
                <motion.div
                  whileHover={hoverLift}
                  className="flex items-center gap-2 rounded-xl border border-emerald-100 bg-emerald-50/70 px-3 py-2.5"
                >
                  <Lock aria-hidden="true" className="h-4 w-4 shrink-0 text-[#15803D]" />
                  <span>{t("landing.myscheme.m4")}</span>
                </motion.div>
              </div>
            </div>
          </motion.div>

          <div className="lg:col-span-7">
            <motion.p
              {...itemMotion(0)}
              className="text-xs font-bold uppercase tracking-wider text-[#15803D]"
            >
              {t("landing.myscheme.faqEyebrow")}
            </motion.p>
            <motion.h2
              {...itemMotion(1)}
              className="mt-1 text-2xl font-extrabold tracking-tight text-[#0F172A] sm:text-3xl"
            >
              {t("landing.myscheme.faqTitle")}
            </motion.h2>

            <div className="mt-6 divide-y divide-emerald-200/70 rounded-2xl border border-emerald-100 bg-white px-5 shadow-xs">
              {FAQ_KEYS.map((qKey, idx) => {
                const isOpen = openFaq === qKey;
                const panelId = `faq-panel-${qKey}`;
                return (
                  <motion.div key={qKey} {...itemMotion(idx)} className="py-3.5">
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      aria-controls={panelId}
                      onClick={() => setOpenFaq(isOpen ? "" : qKey)}
                      className="flex w-full min-h-11 items-center justify-between gap-3 text-left text-sm font-bold text-[#0F172A] transition-colors hover:text-[#15803D]"
                    >
                      <span>{t(`landing.myscheme.faq.${qKey}.q`)}</span>
                      <ChevronDown
                        aria-hidden="true"
                        className={`h-4 w-4 shrink-0 text-[#15803D] transition-transform duration-200 ${
                          isOpen ? "rotate-180" : ""
                        }`}
                      />
                    </button>
                    <AnimatePresence initial={false}>
                      {isOpen && (
                        <motion.p
                          id={panelId}
                          initial={reduceMotion ? false : { opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: "auto" }}
                          exit={reduceMotion ? undefined : { opacity: 0, height: 0 }}
                          transition={{ duration: 0.22, ease: "easeOut" }}
                          className="overflow-hidden pt-2 text-sm leading-relaxed text-slate-600"
                        >
                          {t(`landing.myscheme.faq.${qKey}.a`)}
                        </motion.p>
                      )}
                    </AnimatePresence>
                  </motion.div>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      {/* 7. DARK SLATE-NAVY FOOTER DIRECTORY */}
      <section className="bg-[#1B2436] py-12 text-slate-200">
        <div className="mx-auto grid max-w-6xl gap-8 px-4 sm:grid-cols-2 lg:grid-cols-4">
          <motion.div {...itemMotion(0)}>
            <h3 className="text-base font-extrabold text-white">{t("app.name")}</h3>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">{t("landing.notGov")}</p>
          </motion.div>

          <motion.div {...itemMotion(1)}>
            <h4 className="text-sm font-bold text-white">{t("landing.myscheme.footerQuick")}</h4>
            <ul className="mt-3 space-y-2 text-xs text-slate-300">
              <li>
                <a href="#schemes" className="transition-colors hover:text-white hover:underline">
                  {t("landing.myscheme.navSchemes")}
                </a>
              </li>
              <li>
                <a href="#how-it-works" className="transition-colors hover:text-white hover:underline">
                  {t("landing.myscheme.navHow")}
                </a>
              </li>
              <li>
                <a href="#trust" className="transition-colors hover:text-white hover:underline">
                  {t("landing.myscheme.navTrust")}
                </a>
              </li>
              <li>
                <a href="#faq" className="transition-colors hover:text-white hover:underline">
                  {t("landing.myscheme.faqEyebrow")}
                </a>
              </li>
            </ul>
          </motion.div>

          <motion.div {...itemMotion(2)}>
            <h4 className="text-sm font-bold text-white">{t("landing.myscheme.footerRoles")}</h4>
            <ul className="mt-3 space-y-2 text-xs text-slate-300">
              <li>
                <Link to="/register" className="transition-colors hover:text-white hover:underline">
                  {t("landing.ctaRegister")}
                </Link>
              </li>
              <li>
                <Link to="/login" className="transition-colors hover:text-white hover:underline">
                  {t("landing.ctaLogin")}
                </Link>
              </li>
              <li>{t("landing.roles.institute.title")}</li>
              <li>{t("landing.roles.operator.title")}</li>
              <li>{t("landing.roles.reviewer.title")}</li>
            </ul>
          </motion.div>

          <motion.div {...itemMotion(3)}>
            <h4 className="text-sm font-bold text-white">{t("landing.trustTitle")}</h4>
            <ul className="mt-3 space-y-2 text-xs text-slate-300">
              <li className="flex items-center gap-2">
                <CheckCircle2 aria-hidden="true" className="h-3.5 w-3.5 text-emerald-400" />
                {t("landing.myscheme.m1")}
              </li>
              <li className="flex items-center gap-2">
                <CheckCircle2 aria-hidden="true" className="h-3.5 w-3.5 text-emerald-400" />
                {t("landing.myscheme.m3")}
              </li>
              <li className="flex items-center gap-2">
                <CheckCircle2 aria-hidden="true" className="h-3.5 w-3.5 text-emerald-400" />
                {t("landing.myscheme.m4")}
              </li>
            </ul>
          </motion.div>
        </div>
      </section>
    </div>
  );
}
