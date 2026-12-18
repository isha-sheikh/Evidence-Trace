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
  { label: "User Management", to: "/admin/users", icon: Users, roles: ["Administrator"] },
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
  const [unreadCount, setUnreadCount] = useState<number>(
    () => api.peek<{ unread_count: number }>("/notifications/unread-count")?.unread_count ?? 0
  );

  const showBackButton = location.pathname !== "/dashboard";
  const handleBack = () => {
    const idx = (window.history.state as { idx?: number } | null)?.idx;
    if (typeof idx === "number" && idx > 0) {
      navigate(-1);
    } else {
      navigate("/dashboard");
    }
  };

  const loadUnreadCount = useCallback(
    (force = false) => {
      if (!user) return;
      api
        .get<{ unread_count: number }>("/notifications/unread-count", { ttlMs: 15_000, force })
        .then((res) => setUnreadCount(res.unread_count || 0))
        .catch(() => {
          // non-blocking
        });
    },
    [user]
  );

  useEffect(() => {
    loadUnreadCount(false);
  }, [loadUnreadCount, location.pathname]);

  useEffect(() => {
    const handler = () => {
      api.invalidate(["/notifications"]);
      loadUnreadCount(true);
    };
    window.addEventListener(NOTIFICATIONS_UPDATED_EVENT, handler);
    return () => window.removeEventListener(NOTIFICATIONS_UPDATED_EVENT, handler);
  }, [loadUnreadCount]);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!mobileOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [mobileOpen]);

  const visibleItems = NAV_ITEMS.filter(
    (item) => !item.roles || (user && item.roles.includes(normalizeRole(user.role)))
  );

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between overflow-y-auto et-ribbed-navy border-r border-[#9CB6D0]/20 text-white">
      <div>
        <div className="flex items-center justify-between border-b border-white/10 px-5 py-4">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-white/10 border border-[#B99A63]/55 shadow-sm">
              <ShieldEllipsis className="h-5 w-5 text-[#FFFFFF]" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-wide text-white">
                EVIDENCE<span className="text-[#9CB6D0]">TRACE</span>
              </div>
              <div className="text-[10px] uppercase tracking-widest text-[#B99A63] font-medium">
                Forensic Provenance
              </div>
            </div>
          </Link>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="lg:hidden rounded-lg p-2 text-[#C6D0DB] hover:bg-white/10 hover:text-white min-h-[40px] min-w-[40px] flex items-center justify-center"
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
                    ? "bg-[#243E60] text-white border border-[#9CB6D0]/35 border-l-2 border-l-[#B99A63] shadow-sm"
                    : "text-[#C6D0DB] hover:bg-white/10 hover:text-white border border-transparent"
                }`}
              >
                <Icon className={`h-4 w-4 shrink-0 ${active ? "text-[#B99A63]" : "text-[#9CB6D0]"}`} />
                <span className="flex-1 truncate">{item.label}</span>
                {item.to === "/notifications" && unreadCount > 0 && (
                  <span className="rounded-full bg-[#B99A63] px-1.5 py-0.5 text-[10px] font-bold text-[#14243D]">
                    {unreadCount}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="border-t border-white/10 p-4 space-y-3 bg-[#14243D]/70">
        {user && (
          <div className="rounded-lg border border-[#9CB6D0]/25 bg-[#172C4B]/80 p-3">
            <div className="truncate text-sm font-semibold text-white">{user.full_name}</div>
            <div className="truncate text-xs text-[#9CB6D0]">{user.email}</div>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-1.5">
              <Badge
                variant={
                  normalizeRole(user.role) === "Administrator"
                    ? "amber"
                    : normalizeRole(user.role) === "Senior Investigator"
                      ? "teal"
                      : normalizeRole(user.role) === "Police Officer"
                        ? "emerald"
                        : "cyan"
                }
              >
                {normalizeRole(user.role)}
              </Badge>
              {user.badge_number && <span className="font-mono text-[11px] text-[#C6D0DB]">{user.badge_number}</span>}
            </div>
          </div>
        )}
        <button
          type="button"
          onClick={handleLogout}
          className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-lg border border-[#C6D0DB]/30 bg-white/10 px-3 py-2 text-xs font-medium text-white transition hover:bg-white/20"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign Out
        </button>
        <div className="flex justify-center gap-3 text-[11px] text-[#9CB6D0]">
          <Link to="/privacy" className="hover:text-white">Privacy</Link>
          <span>•</span>
          <Link to="/terms" className="hover:text-white">Terms</Link>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen et-ribbed-workspace text-[#171717] dark:text-[#EAF0F6] flex overflow-x-clip">
      {/* Desktop Navy Sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 sticky top-0 h-screen shadow-xl">{sidebarContent}</aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true" aria-label="Mobile navigation">
          <div className="fixed inset-0 bg-[#14243D]/75 backdrop-blur-[2px]" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10 w-[85vw] max-w-[300px] h-full shadow-2xl">{sidebarContent}</div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0 overflow-x-clip">
        <header className="sticky top-0 z-30 border-b border-[#C6D0DB] bg-white/90 backdrop-blur-md dark:border-[#9CB6D0]/20 dark:bg-[#172C4B]/90 shadow-xs">
          <div className="h-0.5 w-full bg-gradient-to-r from-[#172C4B] via-[#B99A63] to-[#243E60]" />
          <div className="px-4 sm:px-6 lg:px-8 py-3.5 sm:py-4">
            <div className="flex flex-wrap items-center justify-between gap-3 sm:gap-4">
              <div className="flex items-start sm:items-center gap-2.5 sm:gap-3 min-w-0 flex-1 basis-[260px]">
                <button
                  type="button"
                  onClick={() => setMobileOpen(true)}
                  className="lg:hidden shrink-0 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-2 text-[#172C4B] hover:bg-[#EAF0F6] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-white min-h-[40px] min-w-[40px] flex items-center justify-center"
                  aria-label="Open navigation menu"
                >
                  <Menu className="h-5 w-5" />
                </button>
                {showBackButton && (
                  <button
                    type="button"
                    onClick={handleBack}
                    className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-2.5 py-2 sm:py-1.5 text-xs font-medium text-[#171717] hover:border-[#172C4B] hover:bg-[#EAF0F6] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6] min-h-[40px] sm:min-h-0"
                    aria-label="Go back"
                    title="Return to previous view (falls back to Dashboard)"
                  >
                    <ArrowLeft className="h-3.5 w-3.5 text-[#333333] dark:text-[#B99A63]" />
                    <span className="hidden sm:inline">Back</span>
                  </button>
                )}
                <div className="min-w-0 flex-1">
                  <h1 className="text-lg sm:text-xl font-bold tracking-tight text-[#171717] dark:text-white break-words">
                    {title}
                  </h1>
                  {subtitle && (
                    <p className="text-xs sm:text-sm text-[#333333] dark:text-[#C6D0DB] break-words">{subtitle}</p>
                  )}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 sm:gap-2.5 min-w-0 max-w-full">
                {actions}
                <button
                  type="button"
                  onClick={() => void toggleTheme()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-2.5 py-2 sm:py-1.5 text-xs font-medium text-[#171717] hover:border-[#243E60] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
                  aria-label="Toggle color theme"
                  title={theme === "light" ? "Switch to Midnight Navy Theme" : "Switch to Blue-White Architectural Theme"}
                >
                  {theme === "light" ? (
                    <Moon className="h-3.5 w-3.5 text-[#171717]" />
                  ) : (
                    <Sun className="h-3.5 w-3.5 text-[#B99A63]" />
                  )}
                  <span className="hidden md:inline">{theme === "light" ? "Navy Shift" : "Daylight"}</span>
                </button>
              </div>
            </div>
          </div>
        </header>

        <main className="flex-1 min-w-0 px-4 sm:px-6 lg:px-8 py-5 sm:py-6 space-y-5 sm:space-y-6">
          {children}
        </main>

        <footer className="mt-auto border-t border-[#C6D0DB] bg-gradient-to-b from-[#EAF0F6]/80 to-[#243E60]/12 px-4 sm:px-6 lg:px-8 py-3 text-[11px] text-[#404040] dark:border-[#9CB6D0]/20 dark:bg-[#14243D]/70 dark:text-[#C6D0DB]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>EvidenceTrace • Immutable Provenance &amp; Derivative Lineage</span>
            <span className="font-mono text-[10px] text-[#171717] dark:text-[#B99A63]">
              AES-256-GCM • SHA-256 • Chain of Custody
            </span>
          </div>
        </footer>
      </div>
    </div>
  );
}
