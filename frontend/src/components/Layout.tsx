/**
 * Application shell.
 * - Signed out: a light public header (brand, language, sign in) over full-width pages.
 * - Signed in: a sidebar with the links of the user's role, the user's name and role,
 *   and logout; on small screens the sidebar becomes a drop-down menu.
 * The disclaimer is in the footer of every page (CLAUDE.md rule 9).
 */
import { LogIn, LogOut, Menu, ShieldCheck, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { useLogout, useSession } from "@/features/auth/hooks";
import { NAV_BY_ROLE } from "@/features/auth/nav";
import { cn } from "@/lib/utils";

import { Disclaimer } from "./Disclaimer";
import { LanguageSwitcher } from "./LanguageSwitcher";

function Brand({ inverted = false }: { inverted?: boolean }) {
  const { t } = useTranslation();
  return (
    <Link to="/" className="flex items-center gap-2 font-semibold">
      <span
        className={cn(
          "flex h-9 w-9 items-center justify-center rounded-lg",
          inverted ? "bg-white/10 text-white" : "bg-primary text-primary-foreground",
        )}
      >
        <ShieldCheck aria-hidden="true" className="h-5 w-5" />
      </span>
      <span className={cn("text-sm leading-tight sm:text-base", inverted && "text-white")}>
        {t("app.name")}
        <span className={cn("hidden text-xs font-normal sm:block", inverted ? "text-white/70" : "text-muted-foreground")}>
          {t("app.tagline")}
        </span>
      </span>
    </Link>
  );
}

function Footer() {
  return (
    <footer className="border-t border-border bg-card">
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

  useEffect(() => setMenuOpen(false), [location.pathname]);

  const skip = (
    <a href="#main" className="sr-only focus:not-sr-only focus:p-2">
      {t("app.skipToContent")}
    </a>
  );

  if (!user) {
    return (
      <div className="flex min-h-screen flex-col">
        {skip}
        <div className="h-1 bg-gradient-to-r from-accent via-white to-ok" aria-hidden="true" />
        <header className="border-b border-border bg-card">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
            <Brand />
            <div className="flex items-center gap-3">
              <LanguageSwitcher />
              {location.pathname !== "/login" && (
                <Button onClick={() => navigate("/login")}>
                  <LogIn aria-hidden="true" className="h-4 w-4" />
                  {t("auth.login.submit")}
                </Button>
              )}
            </div>
          </div>
        </header>
        <main id="main" className="flex-1">
          {location.pathname === "/" ? (
            <Outlet />
          ) : (
            <div className="mx-auto max-w-6xl px-4 py-10">
              <Outlet />
            </div>
          )}
        </main>
        <Footer />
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
