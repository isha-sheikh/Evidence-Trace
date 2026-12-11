import { useEffect, useState } from "react";
import { Users } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
import type { User, UserRole } from "../types";

export function AdminUsersPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    api
      .get<User[]>("/users")
      .then(setUsers)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load users."))
      .finally(() => setLoading(false));
  }, []);

  const updateUser = async (userId: string, patch: { role?: UserRole; is_active?: boolean; is_verified?: boolean }) => {
    setError(null);
    setSuccess(null);
    try {
      const updated = await api.patch<User>(`/users/${userId}`, patch);
      setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
      setSuccess(`Updated account permissions for ${updated.email}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update user.");
    }
  };

  return (
    <AppShell title="User & Role Management" subtitle="Administrator-only RBAC governance for Investigators, Verifiers, and Admins">
      <ErrorAlert message={error} />
      <SuccessAlert message={success} />
      {loading ? (
        <LoadingState />
      ) : (
        <Card className="overflow-x-auto p-0">
          <div className="flex items-center gap-2 border-b border-slate-800 px-5 py-3.5 text-sm font-semibold text-white">
            <Users className="h-4 w-4 text-cyan-400" /> Registered Accounts ({users.length})
          </div>
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-950/70 text-slate-400 uppercase">
              <tr>
                <th className="px-4 py-3">Analyst</th>
                <th className="px-4 py-3">Organization</th>
                <th className="px-4 py-3">Role</th>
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
                  <td className="px-4 py-3 text-slate-300">{u.organization}</td>
                  <td className="px-4 py-3">
                    <select
                      value={u.role}
                      onChange={(e) => void updateUser(u.id, { role: e.target.value as UserRole })}
                      className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-cyan-200"
                    >
                      <option value="Investigator">Investigator</option>
                      <option value="Verifier">Verifier</option>
                      <option value="Administrator">Administrator</option>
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
      )}
    </AppShell>
  );
}
