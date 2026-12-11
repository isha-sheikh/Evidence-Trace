import React from "react";
import { AlertCircle, CheckCircle2, Copy, Inbox, Loader2, ShieldAlert } from "lucide-react";
import { copyToClipboard } from "../../lib/format";

export function Card({
  children,
  className = "",
  glow = false,
}: {
  children: React.ReactNode;
  className?: string;
  glow?: boolean;
}) {
  return (
    <div className={`forensic-card ${glow ? "forensic-card-glow" : ""} rounded-xl p-5 ${className}`}>
      {children}
    </div>
  );
}

export function Badge({
  children,
  variant = "cyan",
}: {
  children: React.ReactNode;
  variant?: "cyan" | "teal" | "amber" | "red" | "slate" | "emerald";
}) {
  const styles: Record<string, string> = {
    cyan: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
    teal: "bg-teal-500/15 text-teal-300 border-teal-500/30",
    emerald: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    amber: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    red: "bg-rose-500/15 text-rose-300 border-rose-500/30",
    slate: "bg-slate-700/40 text-slate-300 border-slate-600/50",
  };
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${styles[variant]}`}>
      {children}
    </span>
  );
}

export function HashPill({ hash, label }: { hash: string; label?: string }) {
  const [copied, setCopied] = React.useState(false);
  const handleCopy = async () => {
    await copyToClipboard(hash);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <button
      type="button"
      onClick={handleCopy}
      title={`Copy full SHA-256: ${hash}`}
      className="group inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-cyan-500/20 bg-slate-950/70 px-2 py-1 font-mono text-xs text-cyan-300 transition hover:border-cyan-400/50 hover:bg-slate-900"
    >
      {label && <span className="text-slate-400">{label}</span>}
      <span>{hash.slice(0, 12)}…{hash.slice(-8)}</span>
      {copied ? <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5 text-slate-500 group-hover:text-cyan-300" />}
    </button>
  );
}

export function LoadingState({ message = "Loading forensic records..." }: { message?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-16 text-slate-400">
      <Loader2 className="h-7 w-7 animate-spin text-cyan-400" />
      <p className="text-sm">{message}</p>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-700/70 bg-slate-950/40 px-6 py-12 text-center">
      <Inbox className="mb-3 h-9 w-9 text-slate-500" />
      <h3 className="text-base font-semibold text-slate-200">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-slate-400">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorAlert({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div role="alert" className="flex items-start gap-2.5 rounded-lg border border-rose-500/35 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
      <span>{message}</span>
    </div>
  );
}

export function SuccessAlert({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div role="status" className="flex items-start gap-2.5 rounded-lg border border-emerald-500/35 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
      <span>{message}</span>
    </div>
  );
}

export function ModeBadge({ mode }: { mode: "fabric" | "simulation" | string }) {
  if (mode === "fabric") {
    return (
      <Badge variant="emerald">
        <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
        Hyperledger Fabric
      </Badge>
    );
  }
  return (
    <Badge variant="amber">
      <ShieldAlert className="h-3 w-3" />
      Dev Simulation Ledger
    </Badge>
  );
}
