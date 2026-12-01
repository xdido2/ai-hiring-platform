import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { LogOut } from "lucide-react";
import { useMe } from "@/api/staff";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { ErrorPanel } from "@/components/states";
import { clearStaffSession, useStaffToken } from "@/lib/auth";
import { suggestLanguage } from "@/lib/i18n";
import { queryClient } from "@/lib/query";
import { cn } from "@/lib/cn";

function NavItem({ to, children }: { to: string; children: string }) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        cn(
          "relative px-1 py-5 text-[0.95rem] text-ink-soft transition-colors hover:text-ink",
          isActive && "text-ink after:absolute after:inset-x-0 after:bottom-0 after:h-0.5 after:rounded-full after:bg-rose-deep",
        )
      }
    >
      {children}
    </NavLink>
  );
}

/** Staff shell: a quiet top bar, the page below. Guards every staff route. */
export function StaffLayout() {
  const { t } = useTranslation();
  const token = useStaffToken();
  const location = useLocation();
  const navigate = useNavigate();
  const me = useMe(!!token);

  useEffect(() => {
    if (me.data) suggestLanguage(me.data.locale);
  }, [me.data]);

  if (!token) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }

  function signOut() {
    clearStaffSession();
    queryClient.clear();
    navigate("/login", { replace: true });
  }

  return (
    <div className="min-h-dvh">
      <header className="border-b border-line bg-bg/90 backdrop-blur supports-[backdrop-filter]:bg-bg/75 sticky top-0 z-30">
        <div className="mx-auto flex max-w-[1240px] items-center gap-8 px-6">
          <NavLink to="/jobs" className="font-serif text-xl font-medium tracking-tight">
            {t("common.appName")}
          </NavLink>
          <nav className="flex items-center gap-6">
            <NavItem to="/jobs">{t("nav.jobs")}</NavItem>
            <NavItem to="/assistant">{t("nav.assistant")}</NavItem>
          </nav>
          <div className="ml-auto flex items-center gap-4">
            <LanguageSwitch />
            {me.data ? (
              <div className="text-right leading-tight">
                <div className="text-sm font-medium">{me.data.full_name}</div>
                <div className="text-sm text-ink-soft">{t(`nav.roles.${me.data.role}`)}</div>
              </div>
            ) : (
              <Skeleton className="h-9 w-32" />
            )}
            <Button variant="quiet" size="icon-sm" onClick={signOut} aria-label={t("nav.signOut")} title={t("nav.signOut")}>
              <LogOut />
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1240px] px-6 pb-20 pt-10">
        {me.isError ? <ErrorPanel error={me.error} onRetry={() => void me.refetch()} /> : <Outlet />}
      </main>
    </div>
  );
}

/** Role-aware rendering: what the current principal may do (security §2). */
export function useCan() {
  const me = useMe();
  const role = me.data?.role;
  return {
    write: role === "recruiter",
    decide: role === "recruiter" || role === "hiring_manager",
    role,
  };
}
