import React, { useEffect, useState } from "react";
import { AlertTriangle, ShieldAlert, ShieldCheck, UserPlus, Users } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
import { ALL_ROLES } from "../lib/roles";
import type { RolePermissionMatrix, SecurityAuditLog, User, UserRole, VerificationResult } from "../types";

export function AdminUsersPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [securityEvents, setSecurityEvents] = useState<SecurityAuditLog[]>([]);
  const [integrityMismatches, setIntegrityMismatches] = useState<VerificationResult[]>([]);
  const [permMatrix, setPermMatrix] = useState<RolePermissionMatrix | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [newUser, setNewUser] = useState({
    email: "",
    full_name: "",
    organization: "Digital Forensics Unit",
    badge_number: "",
    role: "Police Officer" as UserRole,
    password: "",
  });

  useEffect(() => {
    Promise.all([
      api.get<User[]>("/users"),
      api.get<SecurityAuditLog[]>("/audit/security"),
      api.get<VerificationResult[]>("/verify/history"),
      api.get<RolePermissionMatrix>("/users/permissions"),
    ])
      .then(([uList, secList, verList, matrix]) => {
        setUsers(uList);
        setSecurityEvents(secList.slice(0, 20));
        setIntegrityMismatches(verList.filter((v) => v.result === "MISMATCH_MODIFIED").slice(0, 10));
        setPermMatrix(matrix);
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load admin governance data."))
      .finally(() => setLoading(false));
  }, []);

  const updateUser = async (userId: string, patch: { role?: UserRole; is_active?: boolean; is_verified?: boolean }) => {
    setError(null);
    setSuccess(null);
    try {
      const updated = await api.patch<User>(`/users/${userId}`, patch);
      setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
      setSuccess(`Updated account permissions for ${updated.email}.`);
      const secList = await api.get<SecurityAuditLog[]>("/audit/security");
      setSecurityEvents(secList.slice(0, 20));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update user.");
    }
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
      const secList = await api.get<SecurityAuditLog[]>("/audit/security");
      setSecurityEvents(secList.slice(0, 20));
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
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
        >
          <UserPlus className="h-4 w-4" />
          {showCreate ? "Hide Provision Form" : "Provision User"}
        </button>
      }
    >
      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {showCreate && (
        <Card glow>
          <h2 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
            <UserPlus className="h-4 w-4 text-cyan-400" /> Provision Verified Personnel Account
          </h2>
          <form onSubmit={handleCreateUser} className="grid gap-3 sm:grid-cols-3">
            <input
              type="text"
              required
              minLength={2}
              value={newUser.full_name}
              onChange={(e) => setNewUser({ ...newUser, full_name: e.target.value })}
              placeholder="Full Name"
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
            />
            <input
              type="email"
              required
              value={newUser.email}
              onChange={(e) => setNewUser({ ...newUser, email: e.target.value })}
              placeholder="Work Email"
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
            />
            <select
              value={newUser.role}
              onChange={(e) => setNewUser({ ...newUser, role: e.target.value as UserRole })}
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-cyan-200"
            >
              {ALL_ROLES.map((r) => (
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
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
            />
            <input
              type="text"
              value={newUser.badge_number}
              onChange={(e) => setNewUser({ ...newUser, badge_number: e.target.value })}
              placeholder="Badge # (optional)"
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
            />
            <input
              type="password"
              required
              minLength={10}
              value={newUser.password}
              onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
              placeholder="Strong Password (10+ chars, Aa1!)"
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
            />
            <div className="sm:col-span-3 flex justify-end">
              <button
                type="submit"
                className="cursor-pointer rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
              >
                Create Account
              </button>
            </div>
          </form>
        </Card>
      )}

      {loading ? (
        <LoadingState />
      ) : (
        <div className="space-y-6">
          <Card className="overflow-x-auto p-0">
            <div className="flex items-center gap-2 border-b border-slate-800 px-5 py-3.5 text-sm font-semibold text-white">
              <Users className="h-4 w-4 text-cyan-400" /> Registered Accounts ({users.length})
            </div>
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-950/70 text-slate-400 uppercase">
                <tr>
                  <th className="px-4 py-3">Analyst / Officer</th>
                  <th className="px-4 py-3">Organization &amp; Badge</th>
                  <th className="px-4 py-3">System Role</th>
                  <th className="px-4 py-3">Verified</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="px-4 py-3">
                      <div className="font-medium text-white">{u.full_name}</div>
                      <div className="text-slate-400">{u.email}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-300">
                      {u.organization} {u.badge_number ? `• ${u.badge_number}` : ""}
                    </td>
                    <td className="px-4 py-3">
                      <select
                        value={u.role}
                        onChange={(e) => void updateUser(u.id, { role: e.target.value as UserRole })}
                        className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-cyan-200"
                      >
                        {ALL_ROLES.map((r) => (
                          <option key={r} value={r}>
                            {r}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => void updateUser(u.id, { is_verified: !u.is_verified })}
                        className="cursor-pointer"
                      >
                        <Badge variant={u.is_verified ? "emerald" : "amber"}>
                          {u.is_verified ? "Verified" : "Pending"}
                        </Badge>
                      </button>
                    </td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => void updateUser(u.id, { is_active: !u.is_active })}
                        className="cursor-pointer"
                      >
                        <Badge variant={u.is_active ? "cyan" : "red"}>
                          {u.is_active ? "Active" : "Suspended"}
                        </Badge>
                      </button>
                    </td>
                    <td className="px-4 py-3 text-slate-400 whitespace-nowrap">{formatDateTime(u.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-rose-400" />
                  Security Alerts &amp; Denied Actions ({alertEvents.length})
                </h2>
                <Badge variant={alertEvents.length > 0 ? "red" : "emerald"}>
                  {alertEvents.length > 0 ? "Alerts Logged" : "Clear"}
                </Badge>
              </div>
              {securityEvents.length === 0 ? (
                <p className="text-xs text-slate-400">No security audit records available.</p>
              ) : (
                <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
                  {securityEvents.map((s) => (
                    <div key={s.id} className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2">
                      <div>
                        <span className="font-mono text-cyan-300">{s.event_type}</span>{" "}
                        <span className="text-slate-400">• {s.actor_email}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant={s.outcome === "SUCCESS" ? "emerald" : "red"}>{s.outcome}</Badge>
                        <span className="text-[11px] text-slate-500">{formatDateTime(s.created_at)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-amber-400" />
                  Integrity Verification Mismatches ({integrityMismatches.length})
                </h2>
                <Badge variant={integrityMismatches.length > 0 ? "red" : "emerald"}>
                  {integrityMismatches.length > 0 ? "Tamper Alerts" : "No Mismatches"}
                </Badge>
              </div>
              {integrityMismatches.length === 0 ? (
                <p className="text-xs text-slate-400">No SHA-256 verification mismatches detected.</p>
              ) : (
                <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
                  {integrityMismatches.map((v) => (
                    <div key={v.id} className="rounded-lg border border-rose-500/35 bg-rose-950/20 px-3 py-2 space-y-0.5">
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold text-rose-300">{v.evidence_code || v.evidence_id}</span>
                        <span className="text-[11px] text-slate-400">{formatDateTime(v.created_at)}</span>
                      </div>
                      <div className="text-slate-300">
                        File: {v.uploaded_filename} • By: {v.verified_by_name || v.verified_by_id}
                      </div>
                      <div className="font-mono text-[11px] text-rose-200">
                        Computed: {v.computed_sha256.slice(0, 20)}… ≠ {v.registered_sha256.slice(0, 20)}…
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          {permMatrix && (
            <Card className="overflow-x-auto p-0">
              <div className="flex items-center gap-2 border-b border-slate-800 px-5 py-3.5 text-sm font-semibold text-white">
                <ShieldCheck className="h-4 w-4 text-teal-400" /> Enforced 4-Role Permission Matrix
              </div>
              <table className="w-full text-left text-[11px]">
                <thead className="border-b border-slate-800 bg-slate-950/70 text-slate-400 uppercase">
                  <tr>
                    <th className="px-4 py-2.5">Capability</th>
                    {permMatrix.roles.map((r) => (
                      <th key={r} className="px-3 py-2.5">{r}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {Object.keys(permMatrix.matrix[permMatrix.roles[0]] || {}).map((cap) => (
                    <tr key={cap} className="hover:bg-slate-900/30">
                      <td className="px-4 py-2 font-mono text-slate-300">{cap}</td>
                      {permMatrix.roles.map((r) => (
                        <td key={`${cap}-${r}`} className="px-3 py-2">
                          <Badge variant={permMatrix.matrix[r]?.[cap] ? "emerald" : "slate"}>
                            {permMatrix.matrix[r]?.[cap] ? "Allow" : "Deny"}
                          </Badge>
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
        </div>
      )}
    </AppShell>
  );
}
