/**
 * Application shell.
 * - Signed out: a light public header (brand, language, sign in) over full-width pages.
 * - Signed in: a sidebar with the links of the user's role, the user's name and role,
 *   and logout; on small screens the sidebar becomes a drop-down menu.
 * The disclaimer is in the footer of every page (CLAUDE.md rule 9).
 */
import { LogIn, LogOut, Menu, Search, X } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { useLogout, useSession } from "@/features/auth/hooks";
import { NAV_BY_ROLE } from "@/features/auth/nav";
import { cn } from "@/lib/utils";

import { Disclaimer } from "./Disclaimer";
import { LanguageSwitcher } from "./LanguageSwitcher";

function BrandLogo({ inverted = false }: { inverted?: boolean }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 40 40"
      className="h-10 w-10 shrink-0"
      fill="none"
    >
      <rect
        x="2"
        y="2"
        width="36"
        height="36"
        rx="10"
        fill={inverted ? "rgba(255,255,255,0.12)" : "#0F1E3D"}
      />
      <path
        d="M12 10.5C12 9.67 12.67 9 13.5 9H23L28 14V29.5C28 30.33 27.33 31 26.5 31H13.5C12.67 31 12 30.33 12 29.5V10.5Z"
        fill="#FFFFFF"
      />
      <path d="M23 9L28 14H24C23.45 14 23 13.55 23 13V9Z" fill="#FED7AA" />
      <rect x="15" y="16" width="8" height="2" rx="1" fill="#CBD5E1" />
      <rect x="15" y="20" width="6" height="2" rx="1" fill="#CBD5E1" />
      <circle cx="25.5" cy="25.5" r="6.5" fill="#15803D" stroke={inverted ? "#0F1E3D" : "#FFFFFF"} strokeWidth="1.5" />
      <path
        d="M22.8 25.5L24.6 27.3L28.4 23.5"
        stroke="#FFFFFF"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <rect x="6" y="34" width="28" height="2" rx="1" fill="#EA580C" />
    </svg>
  );
}

function Brand({ inverted = false }: { inverted?: boolean }) {
  const { t } = useTranslation();
  return (
    <Link to="/" className="flex items-center gap-2.5 font-semibold">
      <BrandLogo inverted={inverted} />
      <span className={cn("text-sm leading-tight sm:text-base", inverted && "text-white")}>
        <span className="font-extrabold tracking-tight">{t("app.name")}</span>
        <span className={cn("hidden text-xs font-normal sm:block", inverted ? "text-white/70" : "text-muted-foreground")}>
          {t("app.tagline")}
        </span>
      </span>
    </Link>
  );
}

function Footer({ dark = false }: { dark?: boolean }) {
  return (
    <footer
      className={cn(
        "border-t",
        dark ? "border-white/10 bg-[#161E2E] text-slate-300 [&_p]:text-slate-300 [&_svg]:text-emerald-400" : "border-border bg-card",
      )}
    >
      <div className="mx-auto max-w-6xl px-4 py-4">
        <Disclaimer />
      </div>
    </footer>
  );
}

export function Layout() {
  const { t } = useTranslation();
  const { data: user } = useSession();
  const logout = useLogout();
  const navigate = useNavigate();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const [headerQuery, setHeaderQuery] = useState("");

  useEffect(() => setMenuOpen(false), [location.pathname]);

  function onHeaderSearch(e: FormEvent) {
    e.preventDefault();
    const q = headerQuery.trim();
    navigate(q ? `/register?q=${encodeURIComponent(q)}` : "/register");
  }

  const skip = (
    <a href="#main" className="sr-only focus:not-sr-only focus:p-2">
      {t("app.skipToContent")}
    </a>
  );

  if (!user) {
    const isLanding = location.pathname === "/";
    return (
      <div className={cn("flex min-h-screen flex-col", isLanding && "bg-white text-[#1E293B]")}>
        {skip}
        {!isLanding && (
          <div className="h-1 bg-gradient-to-r from-[#EA580C] via-white to-[#15803D]" aria-hidden="true" />
        )}
        <header
          className={cn(
            "sticky top-0 z-30 border-b backdrop-blur-md",
            isLanding ? "border-slate-200/90 bg-white/95 text-[#0F172A] shadow-xs" : "border-border bg-card",
          )}
        >
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-2.5 md:flex-nowrap">
            <Brand />
            {isLanding && (
              <form
                onSubmit={onHeaderSearch}
                className="hidden w-full max-w-sm items-center rounded-lg border border-slate-200 bg-slate-50/80 px-3 py-1.5 transition-colors focus-within:border-[#15803D] focus-within:bg-white md:flex"
              >
                <input
                  type="search"
                  value={headerQuery}
                  onChange={(e) => setHeaderQuery(e.target.value)}
                  placeholder={t("landing.myscheme.searchPlaceholder")}
                  aria-label={t("landing.myscheme.searchPlaceholder")}
                  className="min-w-0 flex-1 bg-transparent text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none"
                />
                <button
                  type="submit"
                  aria-label={t("landing.myscheme.searchCta")}
                  className="ml-2 text-slate-500 hover:text-[#15803D]"
                >
                  <Search aria-hidden="true" className="h-4 w-4" />
                </button>
              </form>
            )}
            <div className="flex items-center gap-2.5">
              {location.pathname !== "/login" && (
                <Button
                  onClick={() => navigate("/login")}
                  className={cn(
                    isLanding && "rounded-lg bg-[#15803D] text-white hover:bg-[#166534] focus-visible:ring-[#15803D]",
                  )}
                >
                  <LogIn aria-hidden="true" className="h-4 w-4" />
                  {t("auth.login.submit")}
                </Button>
              )}
              <LanguageSwitcher />
            </div>
          </div>
        </header>
        <main id="main" className="relative flex-1">
          {isLanding ? (
            <Outlet />
          ) : (
            <div className="mx-auto max-w-6xl px-4 py-10">
              <Outlet />
            </div>
          )}
        </main>
        <Footer dark={isLanding} />
      </div>
    );
  }

  const items = NAV_BY_ROLE[user.role];
  const nav = (
    <nav aria-label={t("nav.label")} className="space-y-1">
      {items.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.end}
          className={({ isActive }) =>
            cn(
              "flex min-h-11 items-center gap-3 rounded-lg px-3 font-medium transition-colors",
              isActive ? "bg-white text-primary shadow-sm" : "text-sidebar-foreground hover:bg-white/10",
            )
          }
        >
          <item.icon aria-hidden="true" className="h-5 w-5" />
          {t(item.key)}
        </NavLink>
      ))}
    </nav>
  );
  const userBox = (
    <div className="rounded-lg bg-white/5 p-3 text-sidebar-foreground">
      <p className="truncate font-medium text-white">{user.full_name}</p>
      <p className="truncate text-xs">{user.email}</p>
      <p className="mt-1 inline-block rounded-full bg-accent/90 px-2 py-0.5 text-xs font-semibold text-white">
        {t(`roles.${user.role}`)}
      </p>
      <Button
        variant="ghost"
        className="mt-3 w-full justify-start text-sidebar-foreground shadow-none hover:bg-white/10"
        onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/") })}
      >
        <LogOut aria-hidden="true" className="h-4 w-4" />
        {t("auth.logout")}
      </Button>
    </div>
  );

  return (
    <div className="flex min-h-screen">
      {skip}
      <aside className="hidden w-64 shrink-0 flex-col gap-6 bg-sidebar p-4 lg:flex">
        <Brand inverted />
        {nav}
        <div className="mt-auto">{userBox}</div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-border bg-card/95 backdrop-blur">
          <div className="flex items-center justify-between gap-3 px-4 py-2 sm:px-6">
            <div className="flex items-center gap-2 lg:hidden">
              <Button
                variant="outline"
                aria-label={menuOpen ? t("nav.closeMenu") : t("nav.openMenu")}
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen((open) => !open)}
              >
                {menuOpen ? <X className="h-5 w-5" aria-hidden="true" /> : <Menu className="h-5 w-5" aria-hidden="true" />}
              </Button>
              <Brand />
            </div>
            <p className="hidden text-sm text-muted-foreground lg:block">
              {t("nav.signedInAs", { name: user.full_name, role: t(`roles.${user.role}`) })}
            </p>
            <LanguageSwitcher />
          </div>
          {menuOpen && (
            <div className="space-y-4 bg-sidebar p-4 lg:hidden">
              {nav}
              {userBox}
            </div>
          )}
        </header>
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 lg:py-8">
          <Outlet />
        </main>
        <Footer />
      </div>
    </div>
  );
}
