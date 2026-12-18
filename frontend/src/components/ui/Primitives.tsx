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
    <div className={`forensic-card ${glow ? "forensic-card-glow" : ""} min-w-0 rounded-xl p-4 sm:p-5 ${className}`}>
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
    cyan: "bg-[#EAF0F6] text-[#171717] border-[#9CB6D0] dark:bg-[#243E60]/85 dark:text-[#EAF0F6] dark:border-[#9CB6D0]/40",
    teal: "bg-[#172C4B] text-white border-[#172C4B] dark:bg-[#9CB6D0]/20 dark:text-white dark:border-[#9CB6D0]/45",
    emerald:
      "bg-emerald-50 text-emerald-900 border-emerald-300 dark:bg-emerald-950/60 dark:text-emerald-200 dark:border-emerald-500/40",
    amber:
      "bg-[#B99A63]/20 text-[#4A3510] border-[#B99A63]/65 dark:bg-[#B99A63]/20 dark:text-[#F1E0BE] dark:border-[#B99A63]/50",
    red: "bg-rose-50 text-rose-900 border-rose-300 dark:bg-rose-950/60 dark:text-rose-200 dark:border-rose-500/40",
    slate:
      "bg-[#F6F8FB] text-[#262626] border-[#C6D0DB] dark:bg-[#14243D] dark:text-[#EAF0F6] dark:border-[#9CB6D0]/30",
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
      className="group inline-flex max-w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-md border border-[#C6D0DB] bg-[#EAF0F6]/70 px-2 py-1 font-mono text-xs text-[#171717] transition hover:border-[#243E60] hover:bg-[#EAF0F6] dark:border-[#9CB6D0]/30 dark:bg-[#14243D]/85 dark:text-[#FFFFFF] dark:hover:border-[#B99A63]"
    >
      {label && <span className="shrink-0 text-[#333333] dark:text-[#C6D0DB]">{label}</span>}
      <span className="truncate text-[#171717] dark:text-[#FFFFFF]">
        {hash.slice(0, 12)}…{hash.slice(-8)}
      </span>
      {copied ? (
        <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-700 dark:text-emerald-400" />
      ) : (
        <Copy className="h-3.5 w-3.5 shrink-0 text-[#333333] group-hover:text-[#171717] dark:text-[#C6D0DB] dark:group-hover:text-white" />
      )}
    </button>
  );
}

export function LoadingState({ message = "Loading forensic records..." }: { message?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-16 text-[#333333] dark:text-[#C6D0DB]">
      <Loader2 className="h-7 w-7 animate-spin text-[#172C4B] dark:text-[#B99A63]" />
      <p className="text-sm font-medium">{message}</p>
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
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#C6D0DB] bg-[#FFFFFF]/90 px-6 py-12 text-center dark:border-[#9CB6D0]/25 dark:bg-[#172C4B]/50">
      <Inbox className="mb-3 h-9 w-9 text-[#404040] dark:text-[#9CB6D0]" />
      <h3 className="text-base font-semibold text-[#171717] dark:text-white">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-[#404040] dark:text-[#C6D0DB]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorAlert({ message, onRetry }: { message: string | null; onRetry?: () => void }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-2.5 rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-900 dark:border-rose-500/40 dark:bg-rose-950/60 dark:text-rose-100"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-300" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="cursor-pointer rounded-md border border-rose-400/70 bg-white px-2.5 py-1 text-xs font-semibold text-rose-900 hover:bg-rose-100 dark:border-rose-400/50 dark:bg-rose-900/50 dark:text-rose-100 dark:hover:bg-rose-900"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function SuccessAlert({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div
      role="status"
      className="flex items-start gap-2.5 rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900 dark:border-emerald-500/40 dark:bg-emerald-950/60 dark:text-emerald-100"
    >
      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-300" />
      <span>{message}</span>
    </div>
  );
}

export function ModeBadge({ mode }: { mode: "fabric" | "simulation" | string }) {
  if (mode === "fabric") {
    return (
      <Badge variant="emerald">
        <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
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
