import type { OperationalRole, UserRole } from "../types";

export const OPERATIONAL_ROLES: readonly OperationalRole[] = [
  "Police Officer",
  "Forensic Investigator",
  "Senior Investigator",
];

export const ALL_ROLES: readonly UserRole[] = [
  "Police Officer",
  "Forensic Investigator",
  "Senior Investigator",
  "Administrator",
];

export function normalizeRole(role?: string | null): UserRole {
  if (role === "Investigator") return "Forensic Investigator";
  if (role === "Verifier" || role === "Senior Investigator / Supervisor") return "Senior Investigator";
  if (
    role === "Police Officer" ||
    role === "Forensic Investigator" ||
    role === "Senior Investigator" ||
    role === "Administrator"
  ) {
    return role;
  }
  return "Forensic Investigator";
}

export function isAdmin(role?: string | null): boolean {
  return normalizeRole(role) === "Administrator";
}

export function isSupervisorOrAdmin(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Administrator" || r === "Senior Investigator";
}

export function canCreateCase(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Police Officer" || r === "Forensic Investigator" || r === "Administrator";
}

export function canEditCase(role?: string | null): boolean {
  const r = normalizeRole(role);
  return (
    r === "Police Officer" ||
    r === "Forensic Investigator" ||
    r === "Senior Investigator" ||
    r === "Administrator"
  );
}

export function canCloseCase(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Forensic Investigator" || r === "Senior Investigator" || r === "Administrator";
}

export function canDeleteEmptyCase(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Forensic Investigator" || r === "Administrator";
}

export function canRegisterEvidence(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Police Officer" || r === "Forensic Investigator" || r === "Administrator";
}

export function canDeriveEvidence(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Forensic Investigator" || r === "Administrator";
}

export function canEditEvidenceMeta(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Police Officer" || r === "Forensic Investigator" || r === "Administrator";
}

export function canPlaceLegalHold(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Forensic Investigator" || r === "Senior Investigator" || r === "Administrator";
}

export function canTransferCustody(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Police Officer" || r === "Forensic Investigator" || r === "Administrator";
}

export function canCreateApprovalRequest(role?: string | null): boolean {
  const r = normalizeRole(role);
  return r === "Police Officer" || r === "Forensic Investigator" || r === "Administrator";
}

export function canReviewApprovals(role?: string | null): boolean {
  return isSupervisorOrAdmin(role);
}
