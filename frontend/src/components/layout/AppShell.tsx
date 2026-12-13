import React, { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  ArrowLeft,
  Bell,
  Blocks,
  Database,
  FilePlus2,
  FolderKanban,
  GitBranch,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Settings,
  ShieldCheck,
  ShieldEllipsis,
  Sun,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { useTheme } from "../../context/ThemeContext";
import { api, NOTIFICATIONS_UPDATED_EVENT } from "../../lib/api";
import { normalizeRole } from "../../lib/roles";
import { Badge } from "../ui/Primitives";

interface NavItem {
  label: string;
  to: string;
  icon: React.ComponentType<{ className?: string }>;
  roles?: string[];
}

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", to: "/dashboard", icon: LayoutDashboard },
  { label: "Cases", to: "/cases", icon: FolderKanban },
  { label: "Evidence Vault", to: "/evidence", icon: Database },
  { label: "Register Evidence", to: "/evidence/register", icon: FilePlus2, roles: ["Administrator", "Forensic Investigator", "Police Officer"] },
  { label: "Evidence Lineage", to: "/lineage", icon: GitBranch },
  { label: "Chain of Custody", to: "/custody", icon: History },
  { label: "Access Audit", to: "/audit", icon: Activity },
  { label: "Integrity Verify", to: "/verify", icon: ShieldCheck },
  { label: "Blockchain Audit", to: "/blockchain", icon: Blocks },
  { label: "Notifications", to: "/notifications", icon: Bell },
  { label: "Users & Roles", to: "/admin/users", icon: Users, roles: ["Administrator"] },
  { label: "Profile & Settings", to: "/settings", icon: Settings },
];

export function AppShell({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);

  const showBackButton = location.pathname !== "/dashboard";
  const handleBack = () => {
    const idx = (window.history.state as { idx?: number } | null)?.idx;
    if (typeof idx === "number" && idx > 0) {
      navigate(-1);
    } else {
      navigate("/dashboard");
    }
  };

  const loadUnreadCount = useCallback(() => {
    if (!user) return;
    api
      .get<{ unread_count: number }>("/notifications/unread-count")
      .then((res) => setUnreadCount(res.unread_count || 0))
      .catch(() => {
        // non-blocking
      });
  }, [user]);

  useEffect(() => {
    loadUnreadCount();
  }, [loadUnreadCount, location.pathname]);

  useEffect(() => {
    const handler = () => loadUnreadCount();
    window.addEventListener(NOTIFICATIONS_UPDATED_EVENT, handler);
    return () => window.removeEventListener(NOTIFICATIONS_UPDATED_EVENT, handler);
  }, [loadUnreadCount]);

  const visibleItems = NAV_ITEMS.filter(
    (item) => !item.roles || (user && item.roles.includes(normalizeRole(user.role)))
  );

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-[#070e1c] border-r border-cyan-500/15">
      <div>
        <div className="flex items-center justify-between border-b border-cyan-500/15 px-5 py-4">
          <Link to="/dashboard" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-cyan-500/25 to-teal-500/20 border border-cyan-400/40">
              <ShieldEllipsis className="h-5 w-5 text-cyan-300" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-wide text-white">
                EVIDENCE<span className="text-cyan-400">TRACE</span>
              </div>
              <div className="text-[10px] uppercase tracking-widest text-slate-400">Forensic Ledger</div>
            </div>
          </Link>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="lg:hidden rounded-md p-1 text-slate-400 hover:text-white"
            aria-label="Close navigation menu"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="space-y-1 px-3 py-4" aria-label="Primary navigation">
          {visibleItems.map((item) => {
            const Icon = item.icon;
            const active =
              location.pathname === item.to ||
              (item.to === "/evidence" &&
                location.pathname.startsWith("/evidence/") &&
                location.pathname !== "/evidence/register") ||
              (item.to !== "/dashboard" &&
                item.to !== "/evidence" &&
                location.pathname.startsWith(item.to + "/"));
            return (
              <Link
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                  active
                    ? "bg-cyan-500/15 text-cyan-200 border border-cyan-400/30 shadow-[0_0_16px_rgba(6,182,212,0.12)]"
                    : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100 border border-transparent"
                }`}
              >
                <Icon className={`h-4 w-4 ${active ? "text-cyan-300" : "text-slate-500"}`} />
                <span className="flex-1">{item.label}</span>
                {item.to === "/notifications" && unreadCount > 0 && (
                  <span className="rounded-full bg-cyan-500/25 border border-cyan-400/50 px-1.5 py-0.5 text-[10px] font-bold text-cyan-200">
                    {unreadCount}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="border-t border-cyan-500/15 p-4 space-y-3">
        {user && (
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <div className="truncate text-sm font-semibold text-slate-100">{user.full_name}</div>
            <div className="truncate text-xs text-slate-400">{user.email}</div>
            <div className="mt-2 flex items-center justify-between">
              <Badge
                variant={
                  normalizeRole(user.role) === "Administrator"
                    ? "teal"
                    : normalizeRole(user.role) === "Senior Investigator / Supervisor"
                      ? "amber"
                      : normalizeRole(user.role) === "Police Officer"
                        ? "emerald"
                        : "cyan"
                }
              >
                {normalizeRole(user.role)}
              </Badge>
              {user.badge_number && <span className="font-mono text-[11px] text-slate-400">{user.badge_number}</span>}
            </div>
          </div>
        )}
        <button
          type="button"
          onClick={handleLogout}
          className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-lg border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs font-medium text-rose-300 transition hover:bg-rose-500/20"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign Out
        </button>
        <div className="flex justify-center gap-3 text-[11px] text-slate-500">
          <Link to="/privacy" className="hover:text-cyan-300">Privacy</Link>
          <span>•</span>
          <Link to="/terms" className="hover:text-cyan-300">Terms</Link>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#050a14] text-slate-100 forensic-grid-bg flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 sticky top-0 h-screen">{sidebarContent}</aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/70" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10 w-72 max-w-full h-full">{sidebarContent}</div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 border-b border-cyan-500/15 bg-[#050a14]/85 backdrop-blur-md px-4 sm:px-8 py-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                className="lg:hidden rounded-lg border border-slate-700 p-2 text-slate-300 hover:bg-slate-800"
                aria-label="Open navigation menu"
              >
                <Menu className="h-5 w-5" />
              </button>
              {showBackButton && (
                <button
                  type="button"
                  onClick={handleBack}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/60 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-400"
                  aria-label="Go back"
                  title="Return to previous view (falls back to Dashboard)"
                >
                  <ArrowLeft className="h-3.5 w-3.5 text-cyan-400" />
                  <span className="hidden sm:inline">Back</span>
                </button>
              )}
              <div>
                <h1 className="text-xl font-bold tracking-tight text-white">{title}</h1>
                {subtitle && <p className="text-xs sm:text-sm text-slate-400">{subtitle}</p>}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2.5">
              {actions}
              <button
                type="button"
                onClick={() => void toggleTheme()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-300 hover:border-cyan-400"
                aria-label="Toggle color theme"
                title={`Switch to ${theme === "dark" ? "Light" : "Dark"} Mode`}
              >
                {theme === "dark" ? <Sun className="h-3.5 w-3.5 text-amber-300" /> : <Moon className="h-3.5 w-3.5 text-cyan-400" />}
                <span className="hidden md:inline">{theme === "dark" ? "Light" : "Dark"}</span>
              </button>
            </div>
          </div>
        </header>

        <main className="flex-1 px-4 sm:px-8 py-6 space-y-6">
          {children}
        </main>
      </div>
    </div>
  );
}
