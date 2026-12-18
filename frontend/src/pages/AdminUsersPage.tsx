import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRightLeft, ClipboardCheck, Server, ShieldAlert, ShieldCheck, UserPlus, Users } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError, isRequestAborted } from "../lib/api";
import { formatDateTime } from "../lib/format";
import { ALL_ROLES, OPERATIONAL_ROLES, normalizeRole } from "../lib/roles";
import type {
  AdminOverview,
  AdminSystemConfig,
  ApprovalRequest,
  OperationalRole,
  RolePermissionMatrix,
  SecurityAuditLog,
  SystemHealth,
  User,
  VerificationResult,
} from "../types";

export function AdminUsersPage() {
  const { user: currentUser } = useAuth();
  const [users, setUsers] = useState<User[]>(() => api.peek<User[]>("/users") ?? []);
  const [overview, setOverview] = useState<AdminOverview | null>(() => api.peek<AdminOverview>("/users/admin/overview") ?? null);
  const [pendingApprovals, setPendingApprovals] = useState<ApprovalRequest[]>(
    () => (api.peek<ApprovalRequest[]>("/approvals") ?? []).filter((a) => a.status === "PENDING")
  );
  const [sysHealth, setSysHealth] = useState<SystemHealth | null>(() => api.peek<SystemHealth>("/system/health") ?? null);
  const [sysConfig, setSysConfig] = useState<AdminSystemConfig | null>(() => api.peek<AdminSystemConfig>("/system/config") ?? null);
  const [securityEvents, setSecurityEvents] = useState<SecurityAuditLog[]>(
    () => (api.peek<SecurityAuditLog[]>("/audit/security") ?? []).slice(0, 20)
  );
  const [integrityMismatches, setIntegrityMismatches] = useState<VerificationResult[]>(
    () => (api.peek<VerificationResult[]>("/verify/history") ?? []).filter((v) => v.result === "MISMATCH_MODIFIED").slice(0, 10)
  );
  const [permMatrix, setPermMatrix] = useState<RolePermissionMatrix | null>(
    () => api.peek<RolePermissionMatrix>("/users/permissions") ?? null
  );
  const [loading, setLoading] = useState<boolean>(() => !api.peek<AdminOverview>("/users/admin/overview"));
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [pendingRoleDrafts, setPendingRoleDrafts] = useState<Record<string, OperationalRole>>({});
  const [confirmRoleTarget, setConfirmRoleTarget] = useState<{
    user: User;
    nextRole: OperationalRole;
  } | null>(null);
  const [savingRoleId, setSavingRoleId] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [newUser, setNewUser] = useState({
    email: "",
    full_name: "",
    organization: "Digital Forensics Unit",
    badge_number: "",
    role: "Police Officer" as OperationalRole,
    password: "",
  });

  const refreshGovernance = useCallback((force = false, signal?: AbortSignal) => {
    if (force || !api.peek<AdminOverview>("/users/admin/overview")) {
      setLoading(true);
    }
    setError(null);
    Promise.all([
      api.get<User[]>("/users", { force, signal }),
      api.get<AdminOverview>("/users/admin/overview", { force, signal }),
      api.get<ApprovalRequest[]>("/approvals", { force, signal }),
      api.get<SystemHealth>("/system/health", { force, signal }),
      api.get<AdminSystemConfig>("/system/config", { ttlMs: 120_000, force, signal }),
      api.get<SecurityAuditLog[]>("/audit/security", { force, signal }),
      api.get<VerificationResult[]>("/verify/history", { force, signal }),
      api.get<RolePermissionMatrix>("/users/permissions", { ttlMs: 300_000, force, signal }),
    ])
      .then(([uList, ov, apps, health, cfg, secList, verList, matrix]) => {
        setUsers(uList);
        setOverview(ov);
        setPendingApprovals(apps.filter((a) => a.status === "PENDING"));
        setSysHealth(health);
        setSysConfig(cfg);
        setSecurityEvents(secList.slice(0, 20));
        setIntegrityMismatches(verList.filter((v) => v.result === "MISMATCH_MODIFIED").slice(0, 10));
        setPermMatrix(matrix);
      })
      .catch((err) => {
        if (isRequestAborted(err)) return;
        setError(err instanceof ApiError ? err.detail : "Failed to load admin governance data.");
      })
      .finally(() => {
        if (!signal?.aborted) {
          setLoading(false);
        }
      });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    refreshGovernance(false, controller.signal);
    return () => controller.abort();
  }, [refreshGovernance]);

  const updateUser = async (userId: string, patch: { is_active?: boolean; is_verified?: boolean }) => {
    setError(null);
    setSuccess(null);
    try {
      const updated = await api.patch<User>(`/users/${userId}`, patch);
      setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
      setSuccess(`Updated account status for ${updated.email}.`);
      const [secList, ov] = await Promise.all([
        api.get<SecurityAuditLog[]>("/audit/security"),
        api.get<AdminOverview>("/users/admin/overview"),
      ]);
      setSecurityEvents(secList.slice(0, 20));
      setOverview(ov);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update user.");
    }
  };

  const handleStageRole = (target: User, nextRole: OperationalRole) => {
    setError(null);
    setSuccess(null);
    setPendingRoleDrafts((prev) => ({ ...prev, [target.id]: nextRole }));
    if (nextRole !== normalizeRole(target.role)) {
      setConfirmRoleTarget({ user: target, nextRole });
    } else if (confirmRoleTarget?.user.id === target.id) {
      setConfirmRoleTarget(null);
    }
  };

  const handleConfirmRoleAssignment = async () => {
    if (!confirmRoleTarget) return;
    const { user: target, nextRole } = confirmRoleTarget;
    setError(null);
    setSuccess(null);
    setSavingRoleId(target.id);
    try {
      const updated = await api.patch<User>(`/users/${target.id}/role`, { role: nextRole });
      setUsers((prev) => prev.map((u) => (u.id === target.id ? updated : u)));
      setPendingRoleDrafts((prev) => {
        const copy = { ...prev };
        delete copy[target.id];
        return copy;
      });
      setConfirmRoleTarget(null);
      setSuccess(
        `Role updated for ${updated.full_name} (${updated.email}): ${normalizeRole(target.role)} → ${updated.role}. User notified and audit logged.`
      );
      const [uList, secList, ov] = await Promise.all([
        api.get<User[]>("/users"),
        api.get<SecurityAuditLog[]>("/audit/security"),
        api.get<AdminOverview>("/users/admin/overview"),
      ]);
      setUsers(uList);
      setSecurityEvents(secList.slice(0, 20));
      setOverview(ov);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to assign role.");
    } finally {
      setSavingRoleId(null);
    }
  };

  const handleCancelRoleConfirmation = (userId: string) => {
    setPendingRoleDrafts((prev) => {
      const copy = { ...prev };
      delete copy[userId];
      return copy;
    });
    setConfirmRoleTarget(null);
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      const created = await api.post<User>("/users", {
        email: newUser.email.trim(),
        full_name: newUser.full_name.trim(),
        organization: newUser.organization.trim(),
        badge_number: newUser.badge_number.trim() || null,
        role: newUser.role,
        password: newUser.password,
      });
      setUsers((prev) => [created, ...prev]);
      setSuccess(`Provisioned verified account ${created.email} with role ${created.role}.`);
      setShowCreate(false);
      setNewUser({
        email: "",
        full_name: "",
        organization: "Digital Forensics Unit",
        badge_number: "",
        role: "Police Officer",
        password: "",
      });
      const [secList, ov] = await Promise.all([
        api.get<SecurityAuditLog[]>("/audit/security"),
        api.get<AdminOverview>("/users/admin/overview"),
      ]);
      setSecurityEvents(secList.slice(0, 20));
      setOverview(ov);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to create user.");
    }
  };

  const alertEvents = securityEvents.filter((s) => s.outcome === "FAILURE" || s.outcome === "DENIED");

  return (
    <AppShell
      title="User, Role & Security Administration"
      subtitle="Administrator RBAC governance (4 roles), security event monitoring, and integrity mismatch alerts"
      actions={
        <button
          type="button"
          onClick={() => setShowCreate((s) => !s)}
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#172C4B] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#243E60] dark:bg-white dark:text-[#14243D]"
        >
          <UserPlus className="h-4 w-4 text-[#B99A63] dark:text-[#172C4B]" />
          {showCreate ? "Hide Provision Form" : "Provision User"}
        </button>
      }
    >
      <ErrorAlert message={error} onRetry={() => refreshGovernance(true)} />
      <SuccessAlert message={success} />

      {showCreate && (
        <Card glow>
          <h2 className="text-sm font-semibold text-[#171717] dark:text-white mb-4 flex items-center gap-2">
            <UserPlus className="h-4 w-4 text-[#171717] dark:text-[#B99A63]" /> Provision Verified Personnel Account
          </h2>
          <form onSubmit={handleCreateUser} className="grid gap-3 sm:grid-cols-3">
            <input
              type="text"
              required
              minLength={2}
              value={newUser.full_name}
              onChange={(e) => setNewUser({ ...newUser, full_name: e.target.value })}
              placeholder="Full Name"
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
            />
            <input
              type="email"
              required
              value={newUser.email}
              onChange={(e) => setNewUser({ ...newUser, email: e.target.value })}
              placeholder="Work Email"
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
            />
            <select
              value={newUser.role}
              onChange={(e) => setNewUser({ ...newUser, role: e.target.value as OperationalRole })}
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs font-medium text-[#171717]"
            >
              {OPERATIONAL_ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <input
              type="text"
              required
              value={newUser.organization}
              onChange={(e) => setNewUser({ ...newUser, organization: e.target.value })}
              placeholder="Organization"
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
            />
            <input
              type="text"
              value={newUser.badge_number}
              onChange={(e) => setNewUser({ ...newUser, badge_number: e.target.value })}
              placeholder="Badge # (optional)"
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
            />
            <input
              type="password"
              required
              minLength={10}
              value={newUser.password}
              onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
              placeholder="Strong Password (10+ chars, Aa1!)"
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
            />
            <div className="sm:col-span-3 flex justify-end">
              <button
                type="submit"
                className="cursor-pointer rounded-lg bg-[#172C4B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#243E60]"
              >
                Create Account
              </button>
            </div>
          </form>
        </Card>
      )}

      {loading && !overview ? (
        <LoadingState />
      ) : (
        <div className="space-y-6">
          {overview && (
            <>
              <div className="grid gap-3.5 sm:gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
                <Card>
                  <div className="text-xs font-medium text-[#333333] dark:text-[#C6D0DB]">Total Users</div>
                  <div className="mt-1 text-2xl font-bold text-[#171717] dark:text-white">{overview.total_users}</div>
                  <div className="mt-1 text-[11px] text-emerald-700 dark:text-emerald-300">
                    {overview.active_users} active / {overview.inactive_users} inactive
                  </div>
                </Card>
                <Card>
                  <div className="text-xs font-medium text-[#333333] dark:text-[#C6D0DB]">Pending Approvals</div>
                  <div className="mt-1 text-2xl font-bold text-[#7A5E2E] dark:text-[#B99A63]">{overview.pending_approvals_count}</div>
                  <Link to="/notifications" className="mt-1 inline-block text-[11px] font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline">
                    Review queue →
                  </Link>
                </Card>
                <Card>
                  <div className="text-xs font-medium text-[#333333] dark:text-[#C6D0DB]">Pending Custody Transfers</div>
                  <div className="mt-1 text-2xl font-bold text-[#171717] dark:text-[#EAF0F6]">{overview.pending_custody_count}</div>
                  <Link to="/custody" className="mt-1 inline-block text-[11px] font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline">
                    Inspect transfers →
                  </Link>
                </Card>
                <Card>
                  <div className="text-xs font-medium text-[#333333] dark:text-[#C6D0DB]">Security Alerts</div>
                  <div className="mt-1 text-2xl font-bold text-rose-700 dark:text-rose-300">{overview.security_alerts_count}</div>
                  <div className="mt-1 text-[11px] text-[#404040] dark:text-[#CBD5E1]">
                    {overview.security_audit_count} sec / {overview.access_audit_count} access logs
                  </div>
                </Card>
                <Card>
                  <div className="text-xs font-medium text-[#333333] dark:text-[#C6D0DB]">Integrity Failures</div>
                  <div className="mt-1 text-2xl font-bold text-rose-700 dark:text-rose-300">{overview.integrity_mismatch_count}</div>
                  <Link to="/verify" className="mt-1 inline-block text-[11px] font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline">
                    Verify vault →
                  </Link>
                </Card>
              </div>

              <Card>
                <div className="text-xs font-semibold uppercase tracking-wider text-[#333333] dark:text-[#C6D0DB] mb-3">
                  Registered Personnel Grouped by 4 System Roles
                </div>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                  {ALL_ROLES.map((role) => (
                    <div key={role} className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3.5 py-2.5 flex items-center justify-between">
                      <span className="text-[#171717] dark:text-white font-medium">{role}</span>
                      <Badge variant="cyan">{overview.users_by_role[role] ?? 0}</Badge>
                    </div>
                  ))}
                </div>
              </Card>
            </>
          )}

          {confirmRoleTarget && (
            <Card glow className="border-[#B99A63] bg-[#FFFDF7] dark:bg-[#172C4B]">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="space-y-1 text-xs">
                  <div className="font-semibold text-[#171717] dark:text-white flex items-center gap-1.5">
                    <ShieldCheck className="h-4 w-4 text-[#B99A63]" />
                    Confirm Operational Role Assignment
                  </div>
                  <p className="text-[#333333] dark:text-[#EAF0F6]">
                    Change role for <strong>{confirmRoleTarget.user.full_name}</strong> ({confirmRoleTarget.user.email}) from{" "}
                    <Badge variant="amber">{normalizeRole(confirmRoleTarget.user.role)}</Badge> to{" "}
                    <Badge variant="emerald">{confirmRoleTarget.nextRole}</Badge>?
                  </p>
                  <p className="text-[11px] text-[#404040] dark:text-[#C6D0DB]">
                    Saving updates backend authorization immediately, invalidates prior sessions, notifies the affected user, and writes an audit record.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <button
                    type="button"
                    disabled={savingRoleId === confirmRoleTarget.user.id}
                    onClick={() => void handleConfirmRoleAssignment()}
                    className="cursor-pointer rounded-lg bg-[#172C4B] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#243E60] disabled:opacity-50 dark:bg-white dark:text-[#14243D]"
                  >
                    {savingRoleId === confirmRoleTarget.user.id ? "Saving Role..." : "Confirm & Save Role"}
                  </button>
                  <button
                    type="button"
                    disabled={savingRoleId === confirmRoleTarget.user.id}
                    onClick={() => handleCancelRoleConfirmation(confirmRoleTarget.user.id)}
                    className="cursor-pointer rounded-lg border border-[#C6D0DB] bg-white px-3.5 py-2 text-xs font-medium text-[#171717] hover:bg-[#EAF0F6] dark:bg-transparent dark:text-white"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            </Card>
          )}

          <Card className="p-0 overflow-hidden">
            <div className="flex items-center gap-2 border-b border-[#C6D0DB] dark:border-[#9CB6D0]/20 px-4 sm:px-5 py-3.5 text-sm font-semibold text-[#171717] dark:text-white">
              <Users className="h-4 w-4 text-[#171717] dark:text-[#B99A63]" /> Registered Accounts ({users.length})
            </div>
            <div className="md:hidden divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
              {users.map((u) => {
                const canonicalRole = normalizeRole(u.role);
                const isProtectedAdmin = canonicalRole === "Administrator" || u.id === currentUser?.id;
                const stagedRole = pendingRoleDrafts[u.id] ?? (canonicalRole as OperationalRole);
                const hasPendingChange = !isProtectedAdmin && stagedRole !== canonicalRole;
                return (
                  <div key={`m-user-${u.id}`} className="p-4 space-y-2.5 text-xs">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-semibold text-[#171717] dark:text-white break-words">{u.full_name}</div>
                        <div className="text-[#333333] dark:text-[#C6D0DB] break-all">{u.email}</div>
                        <div className="text-[11px] text-[#404040] dark:text-[#C6D0DB] mt-0.5 break-words">
                          {u.organization} {u.badge_number ? `• ${u.badge_number}` : ""}
                        </div>
                      </div>
                      <span className="text-[11px] text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(u.created_at)}</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <Badge variant={canonicalRole === "Administrator" ? "amber" : "cyan"}>{canonicalRole}</Badge>
                      {isProtectedAdmin ? (
                        <span className="text-[11px] text-[#404040] dark:text-[#C6D0DB]">
                          Protected Administrator account
                        </span>
                      ) : (
                        <>
                          <select
                            aria-label={`Assign operational role for ${u.email}`}
                            value={stagedRole}
                            onChange={(e) => handleStageRole(u, e.target.value as OperationalRole)}
                            className="et-input w-full sm:w-auto min-w-0 rounded border border-[#C6D0DB] bg-[#F6F8FB] px-2.5 py-1.5 text-xs font-medium text-[#171717]"
                          >
                            {OPERATIONAL_ROLES.map((r) => (
                              <option key={r} value={r}>
                                {r}
                              </option>
                            ))}
                          </select>
                          {hasPendingChange && (
                            <button
                              type="button"
                              onClick={() => setConfirmRoleTarget({ user: u, nextRole: stagedRole })}
                              className="cursor-pointer rounded bg-[#172C4B] px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-[#243E60]"
                            >
                              Save Role
                            </button>
                          )}
                        </>
                      )}
                      <button
                        type="button"
                        onClick={() => void updateUser(u.id, { is_verified: !u.is_verified })}
                        className="cursor-pointer"
                      >
                        <Badge variant={u.is_verified ? "emerald" : "amber"}>
                          {u.is_verified ? "Verified" : "Pending"}
                        </Badge>
                      </button>
                      <button
                        type="button"
                        onClick={() => void updateUser(u.id, { is_active: !u.is_active })}
                        className="cursor-pointer"
                      >
                        <Badge variant={u.is_active ? "cyan" : "red"}>
                          {u.is_active ? "Active" : "Suspended"}
                        </Badge>
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="et-table-head border-b border-[#C6D0DB] bg-[#EAF0F6] text-[#171717] uppercase">
                  <tr>
                    <th className="px-4 py-3">User Name &amp; Email</th>
                    <th className="px-4 py-3">Organization &amp; Badge</th>
                    <th className="px-4 py-3">Current Role</th>
                    <th className="px-4 py-3">Assign Operational Role</th>
                    <th className="px-4 py-3">Account Status</th>
                    <th className="px-4 py-3">Created</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
                  {users.map((u) => {
                    const canonicalRole = normalizeRole(u.role);
                    const isProtectedAdmin = canonicalRole === "Administrator" || u.id === currentUser?.id;
                    const stagedRole = pendingRoleDrafts[u.id] ?? (canonicalRole as OperationalRole);
                    const hasPendingChange = !isProtectedAdmin && stagedRole !== canonicalRole;
                    return (
                      <tr key={u.id} className="hover:bg-[#F6F8FB] dark:hover:bg-white/5">
                        <td className="px-4 py-3">
                          <div className="font-semibold text-[#171717] dark:text-white">{u.full_name}</div>
                          <div className="text-[#404040] dark:text-[#C6D0DB]">{u.email}</div>
                        </td>
                        <td className="px-4 py-3 text-[#262626] dark:text-[#C6D0DB]">
                          {u.organization} {u.badge_number ? `• ${u.badge_number}` : ""}
                        </td>
                        <td className="px-4 py-3">
                          <Badge variant={canonicalRole === "Administrator" ? "amber" : "cyan"}>{canonicalRole}</Badge>
                        </td>
                        <td className="px-4 py-3">
                          {isProtectedAdmin ? (
                            <span className="text-[11px] font-medium text-[#404040] dark:text-[#C6D0DB]">
                              Administrator (Protected)
                            </span>
                          ) : (
                            <div className="flex items-center gap-2">
                              <select
                                aria-label={`Operational role for ${u.email}`}
                                value={stagedRole}
                                onChange={(e) => handleStageRole(u, e.target.value as OperationalRole)}
                                className="et-input rounded border border-[#C6D0DB] bg-[#F6F8FB] px-2 py-1 text-xs font-medium text-[#171717]"
                              >
                                {OPERATIONAL_ROLES.map((r) => (
                                  <option key={r} value={r}>
                                    {r}
                                  </option>
                                ))}
                              </select>
                              {hasPendingChange && (
                                <button
                                  type="button"
                                  onClick={() => setConfirmRoleTarget({ user: u, nextRole: stagedRole })}
                                  className="cursor-pointer rounded bg-[#172C4B] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#243E60]"
                                >
                                  Save Role
                                </button>
                              )}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => void updateUser(u.id, { is_verified: !u.is_verified })}
                              className="cursor-pointer"
                            >
                              <Badge variant={u.is_verified ? "emerald" : "amber"}>
                                {u.is_verified ? "Verified" : "Pending"}
                              </Badge>
                            </button>
                            <button
                              type="button"
                              onClick={() => void updateUser(u.id, { is_active: !u.is_active })}
                              className="cursor-pointer"
                            >
                              <Badge variant={u.is_active ? "cyan" : "red"}>
                                {u.is_active ? "Active" : "Suspended"}
                              </Badge>
                            </button>
                          </div>
                        </td>
                        <td className="px-4 py-3 text-[#404040] dark:text-[#CBD5E1] whitespace-nowrap">{formatDateTime(u.created_at)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-rose-700 dark:text-rose-400" />
                  Security Alerts &amp; Denied Actions ({alertEvents.length})
                </h2>
                <Badge variant={alertEvents.length > 0 ? "red" : "emerald"}>
                  {alertEvents.length > 0 ? "Alerts Logged" : "Clear"}
                </Badge>
              </div>
              {securityEvents.length === 0 ? (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB]">No security audit records available.</p>
              ) : (
                <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
                  {securityEvents.map((s) => (
                    <div key={s.id} className="et-surface flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2">
                      <div className="min-w-0">
                        <span className="font-mono font-semibold text-[#202020] dark:text-[#9CB6D0] break-all">{s.event_type}</span>{" "}
                        <span className="text-[#404040] dark:text-[#C6D0DB] break-all">• {s.actor_email}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant={s.outcome === "SUCCESS" ? "emerald" : "red"}>{s.outcome}</Badge>
                        <span className="text-[11px] text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(s.created_at)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-[#7A5E2E] dark:text-[#B99A63]" />
                  Integrity Verification Mismatches ({integrityMismatches.length})
                </h2>
                <Badge variant={integrityMismatches.length > 0 ? "red" : "emerald"}>
                  {integrityMismatches.length > 0 ? "Tamper Alerts" : "No Mismatches"}
                </Badge>
              </div>
              {integrityMismatches.length === 0 ? (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB]">No SHA-256 verification mismatches detected.</p>
              ) : (
                <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
                  {integrityMismatches.map((v) => (
                    <div key={v.id} className="rounded-lg border border-rose-300 bg-rose-50 dark:border-rose-500/35 dark:bg-rose-950/30 px-3 py-2 space-y-0.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-rose-900 dark:text-rose-200">{v.evidence_code || v.evidence_id}</span>
                        <span className="text-[11px] text-[#404040] dark:text-[#C6D0DB]">{formatDateTime(v.created_at)}</span>
                      </div>
                      <div className="text-[#171717] dark:text-white break-all">
                        File: {v.uploaded_filename} • By: {v.verified_by_name || v.verified_by_id}
                      </div>
                      <div className="font-mono text-[11px] text-rose-800 dark:text-rose-200 break-all">
                        Computed: {v.computed_sha256.slice(0, 20)}… ≠ {v.registered_sha256.slice(0, 20)}…
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <ClipboardCheck className="h-4 w-4 text-[#7A5E2E] dark:text-[#B99A63]" />
                  Pending Approval Requests ({pendingApprovals.length})
                </h2>
                <Link to="/notifications" className="text-xs font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline">Open Workflow →</Link>
              </div>
              {pendingApprovals.length === 0 ? (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB]">No pending approval requests.</p>
              ) : (
                <div className="space-y-2 max-h-56 overflow-y-auto text-xs">
                  {pendingApprovals.map((a) => (
                    <div key={a.id} className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 flex items-center justify-between gap-2">
                      <div>
                        <span className="font-mono font-semibold text-[#202020] dark:text-[#9CB6D0]">{a.request_type}</span>{" "}
                        <span className="text-[#333333] dark:text-[#C6D0DB]">• {a.entity_label || a.entity_id.slice(0, 8)}</span>
                        <div className="text-[11px] text-[#404040] dark:text-[#CBD5E1]">By {a.requested_by_name || a.requested_by_id}</div>
                      </div>
                      <Badge variant="amber">{a.status}</Badge>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <ArrowRightLeft className="h-4 w-4 text-[#171717] dark:text-[#9CB6D0]" />
                  Pending Custody Transfers ({overview?.pending_custody_count ?? 0})
                </h2>
                <Link to="/custody" className="text-xs font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline">Manage Custody →</Link>
              </div>
              {!overview || overview.pending_custody.length === 0 ? (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB]">No custody transfers currently awaiting receiver acknowledgement.</p>
              ) : (
                <div className="space-y-2 max-h-56 overflow-y-auto text-xs">
                  {overview.pending_custody.map((c) => (
                    <div key={c.id} className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2">
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold text-[#202020] dark:text-[#9CB6D0]">{c.evidence_code}</span>
                        <span className="text-[11px] text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(c.created_at)}</span>
                      </div>
                      <div className="text-[#171717] dark:text-white">{c.sender_name} → {c.receiver_name} ({c.location})</div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          {sysConfig && sysHealth && (
            <Card className="space-y-3">
              <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                <Server className="h-4 w-4 text-[#171717] dark:text-[#B99A63]" />
                System Health &amp; Redacted Security Configuration
              </h2>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                <div className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-3">
                  <div className="text-[#404040] dark:text-[#CBD5E1]">Environment &amp; DB</div>
                  <div className="mt-1 font-mono font-semibold text-[#171717] dark:text-white">
                    {sysConfig.app_env} • {sysHealth.database.dialect} ({sysHealth.database.connected ? "OK" : "ERR"})
                  </div>
                </div>
                <div className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-3">
                  <div className="text-[#404040] dark:text-[#CBD5E1]">Storage &amp; Crypto</div>
                  <div className="mt-1 font-mono font-semibold text-[#171717] dark:text-[#EAF0F6]">
                    {sysConfig.storage_backend} • {sysHealth.cryptography.file_encryption}
                  </div>
                </div>
                <div className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-3">
                  <div className="text-[#404040] dark:text-[#CBD5E1]">Blockchain Mode</div>
                  <div className="mt-1 font-mono font-semibold text-[#171717] dark:text-[#B99A63]">
                    {sysConfig.fabric_mode} ({sysConfig.fabric_channel_name})
                  </div>
                </div>
                <div className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-3">
                  <div className="text-[#404040] dark:text-[#CBD5E1]">Keys &amp; Email Mode</div>
                  <div className="mt-1 font-mono font-semibold text-emerald-700 dark:text-emerald-300">
                    JWT/AES/HMAC: {sysConfig.secrets_configured.jwt_secret && sysConfig.secrets_configured.aes_256_key ? "Configured" : "Check"} • {sysConfig.email_mode}
                  </div>
                </div>
              </div>
            </Card>
          )}

          {permMatrix && (
            <Card className="p-0 overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#C6D0DB] dark:border-[#9CB6D0]/20 px-4 sm:px-5 py-3.5 text-sm font-semibold text-[#171717] dark:text-white">
                <span className="flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-[#171717] dark:text-[#B99A63]" /> Enforced 4-Role Permission Matrix
                </span>
                <span className="md:hidden text-[11px] font-normal text-[#404040] dark:text-[#C6D0DB]">
                  Swipe horizontally to compare roles
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[11px]">
                  <thead className="et-table-head border-b border-[#C6D0DB] bg-[#EAF0F6] text-[#171717] uppercase">
                    <tr>
                      <th className="sticky left-0 z-10 sticky-col-bg px-4 py-2.5">Capability</th>
                      {permMatrix.roles.map((r) => (
                        <th key={r} className="px-3 py-2.5 whitespace-nowrap">{r}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
                    {Object.keys(permMatrix.matrix[permMatrix.roles[0]] || {}).map((cap) => (
                      <tr key={cap} className="hover:bg-[#F6F8FB] dark:hover:bg-white/5">
                        <td className="sticky left-0 z-10 sticky-col-bg px-4 py-2 font-mono font-medium text-[#171717] dark:text-white whitespace-nowrap">{cap}</td>
                        {permMatrix.roles.map((r) => (
                          <td key={`${cap}-${r}`} className="px-3 py-2 whitespace-nowrap">
                            <Badge variant={permMatrix.matrix[r]?.[cap] ? "emerald" : "slate"}>
                              {permMatrix.matrix[r]?.[cap] ? "Allow" : "Deny"}
                            </Badge>
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </div>
      )}
    </AppShell>
  );
}
