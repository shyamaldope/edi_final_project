/** Page frame: header (app name, language switcher, user + logout), main, disclaimer footer. */
import { LogOut } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, Outlet, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { useLogout, useSession } from "@/features/auth/hooks";

import { Disclaimer } from "./Disclaimer";
import { LanguageSwitcher } from "./LanguageSwitcher";

export function Layout() {
  const { t } = useTranslation();
  const { data: user } = useSession();
  const logout = useLogout();
  const navigate = useNavigate();

  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:p-2">
        {t("app.skipToContent")}
      </a>
      <header className="border-b border-border">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <Link to="/" className="text-lg font-semibold">
            {t("app.name")}
          </Link>
          <div className="flex items-center gap-3">
            <LanguageSwitcher />
            {user && (
              <Button
                variant="outline"
                onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/login") })}
              >
                <LogOut aria-hidden="true" className="h-4 w-4" />
                {t("auth.logout")}
              </Button>
            )}
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">
        <Outlet />
      </main>
      <footer className="border-t border-border">
        <div className="mx-auto max-w-5xl px-4 py-4">
          <Disclaimer />
        </div>
      </footer>
    </div>
  );
}
