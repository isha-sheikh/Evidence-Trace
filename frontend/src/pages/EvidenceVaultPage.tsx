import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Download, Eye, FilePlus2, GitBranch, Search, ShieldCheck } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import {
  Badge,
  Card,
  EmptyState,
  ErrorAlert,
  HashPill,
  LoadingState,
  ModeBadge,
  SuccessAlert,
} from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError, isRequestAborted } from "../lib/api";
import { formatBytes, formatDateTime } from "../lib/format";
import { canRegisterEvidence } from "../lib/roles";
import type { EvidenceItem, ForensicCase } from "../types";

const EVIDENCE_TYPES = [
  { value: "", label: "All Artifact Types" },
  { value: "image", label: "Image" },
  { value: "video", label: "Video" },
  { value: "document", label: "Document" },
  { value: "email", label: "Email" },
  { value: "log", label: "System Log" },
  { value: "mobile_extraction", label: "Mobile Extraction" },
  { value: "chat_record", label: "Chat Record" },
  { value: "other", label: "Other" },
];

const PAGE_SIZE = 20;

export function EvidenceVaultPage() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const initialQs = (() => {
    const qs = new URLSearchParams();
    const cid = params.get("caseId") || "";
    if (cid) qs.set("case_id", cid);
    qs.set("sort_by", "created_at");
    qs.set("sort_dir", "desc");
    qs.set("limit", String(PAGE_SIZE));
    qs.set("offset", "0");
    return `/evidence?${qs.toString()}`;
  })();
  const initialPeek = api.peekWithHeaders<EvidenceItem[]>(initialQs);
  const [items, setItems] = useState<EvidenceItem[]>(() => initialPeek?.data ?? []);
  const [totalCount, setTotalCount] = useState<number>(() => {
    const hdr = initialPeek?.headers.get("X-Total-Count");
    return hdr ? Number(hdr) : initialPeek?.data.length ?? 0;
  });
  const [cases, setCases] = useState<ForensicCase[]>(() => api.peek<ForensicCase[]>("/cases") ?? []);
  const [caseFilter, setCaseFilter] = useState(params.get("caseId") || "");
  const [typeFilter, setTypeFilter] = useState("");
  const [classificationFilter, setClassificationFilter] = useState("");
  const [dispositionFilter, setDispositionFilter] = useState("");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState<boolean>(() => !initialPeek);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadVault = useCallback(
    async (
      cid: string,
      etype: string,
      cls: string,
      disp: string,
      sortCol: string,
      dir: string,
      pageIndex: number,
      query: string,
      force = false,
      signal?: AbortSignal
    ) => {
      const qs = new URLSearchParams();
      if (cid) qs.set("case_id", cid);
      if (etype) qs.set("evidence_type", etype);
      if (cls) qs.set("classification", cls);
      if (disp) qs.set("disposition_status", disp);
      if (query.trim()) qs.set("search", query.trim());
      qs.set("sort_by", sortCol);
      qs.set("sort_dir", dir);
      qs.set("limit", String(PAGE_SIZE));
      qs.set("offset", String(pageIndex * PAGE_SIZE));
      const evPath = `/evidence?${qs.toString()}`;
      if (force || !api.peekWithHeaders<EvidenceItem[]>(evPath)) {
        setLoading(true);
      }
      setError(null);
      try {
        const [evRes, caseList] = await Promise.all([
          api.getWithHeaders<EvidenceItem[]>(evPath, { force, signal }),
          api.get<ForensicCase[]>("/cases", { force, signal }),
        ]);
        setItems(evRes.data);
        const rawTotal = evRes.headers.get("X-Total-Count");
        setTotalCount(rawTotal ? Number(rawTotal) : evRes.data.length);
        setCases(caseList);
      } catch (err) {
        if (isRequestAborted(err)) return;
        setError(err instanceof ApiError ? err.detail : "Failed to load evidence registry.");
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    []
  );

  useEffect(() => {
    const cid = params.get("caseId") || "";
    setCaseFilter(cid);
    setPage(0);
  }, [params]);

  useEffect(() => {
    const controller = new AbortController();
    const delay = search.trim() ? 150 : 0;
    const timer = setTimeout(() => {
      void loadVault(caseFilter, typeFilter, classificationFilter, dispositionFilter, sortBy, sortDir, page, search, false, controller.signal);
    }, delay);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [caseFilter, typeFilter, classificationFilter, dispositionFilter, sortBy, sortDir, page, search, loadVault]);

  const handleDownload = async (ev: EvidenceItem) => {
    setError(null);
    setSuccess(null);
    try {
      const { blob, filename } = await api.downloadBlob(`/evidence/${ev.id}/download`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      setSuccess(`Decrypted ${ev.evidence_code} downloaded and DOWNLOAD audit logged.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Artifact download failed.");
    }
  };

  const canRegister = canRegisterEvidence(user?.role);
  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));

  return (
    <AppShell
      title="Evidence Registry & Vault"
      subtitle="Browse encrypted off-chain artifacts, SHA-256 baselines, custody status, legal holds, and storage locations"
      actions={
        canRegister && (
          <Link
            to={caseFilter ? `/evidence/register?caseId=${caseFilter}` : "/evidence/register"}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#172C4B] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#243E60] dark:bg-white dark:text-[#14243D]"
          >
            <FilePlus2 className="h-4 w-4 text-[#B99A63] dark:text-[#172C4B]" /> Register Evidence
          </Link>
        )
      }
    >
      <ErrorAlert
        message={error}
        onRetry={() =>
          void loadVault(
            caseFilter,
            typeFilter,
            classificationFilter,
            dispositionFilter,
            sortBy,
            sortDir,
            page,
            search,
            true
          )
        }
      />
      <SuccessAlert message={success} />

      <Card className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <div className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-[#404040] dark:text-[#9CB6D0]" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(0);
              }}
              placeholder="Search code, title, filename, location, SHA-256..."
              className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] pl-9 pr-3 py-2 text-xs text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
            />
          </div>
          <select
            value={caseFilter}
            onChange={(e) => {
              const val = e.target.value;
              setCaseFilter(val);
              setPage(0);
              setParams(val ? { caseId: val } : {});
            }}
            className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
          >
            <option value="">All Authorized Cases</option>
            {cases.map((c) => (
              <option key={c.id} value={c.id}>
                {c.case_number} — {c.title}
              </option>
            ))}
          </select>
          <select
            value={typeFilter}
            onChange={(e) => {
              setTypeFilter(e.target.value);
              setPage(0);
            }}
            className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
          >
            {EVIDENCE_TYPES.map((t) => (
              <option key={t.value || "all"} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </div>

        <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
          <select
            value={classificationFilter}
            onChange={(e) => {
              setClassificationFilter(e.target.value);
              setPage(0);
            }}
            className="et-input w-full min-w-0 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
          >
            <option value="">All Classifications</option>
            <option value="original">Original Evidence (G0)</option>
            <option value="derivative">Derivative Evidence (G1+)</option>
          </select>
          <select
            value={dispositionFilter}
            onChange={(e) => {
              setDispositionFilter(e.target.value);
              setPage(0);
            }}
            className="et-input w-full min-w-0 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
          >
            <option value="">All Dispositions</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="LEGAL_HOLD">LEGAL_HOLD</option>
            <option value="ARCHIVED">ARCHIVED</option>
            <option value="DISPOSED">DISPOSED</option>
          </select>
          <select
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value);
              setPage(0);
            }}
            className="et-input w-full min-w-0 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
          >
            <option value="created_at">Sort by: Registration Date</option>
            <option value="evidence_code">Sort by: Evidence Code</option>
            <option value="title">Sort by: Title</option>
            <option value="generation">Sort by: Generation</option>
            <option value="file_size_bytes">Sort by: File Size</option>
          </select>
          <select
            value={sortDir}
            onChange={(e) => {
              setSortDir(e.target.value as "asc" | "desc");
              setPage(0);
            }}
            className="et-input w-full min-w-0 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
          >
            <option value="desc">Order: Descending</option>
            <option value="asc">Order: Ascending</option>
          </select>
        </div>
      </Card>

      {loading && items.length === 0 ? (
        <LoadingState message="Decrypting registry metadata..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="No Matching Evidence Artifacts"
          description="Adjust your search filters or register original digital evidence inside an authorized case."
          action={
            canRegister && (
              <Link
                to="/evidence/register"
                className="rounded-lg bg-[#172C4B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#243E60]"
              >
                Register Evidence
              </Link>
            )
          }
        />
      ) : (
        <div className="space-y-3">
          {items.map((ev) => (
            <Card key={ev.id} className="space-y-3 transition hover:border-[#243E60]">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      to={`/evidence/${ev.id}`}
                      className="font-mono text-xs font-bold text-[#202020] dark:text-[#9CB6D0] hover:underline"
                    >
                      {ev.evidence_code}
                    </Link>
                    <Badge variant={ev.generation === 0 ? "teal" : "cyan"}>
                      {ev.generation === 0 ? "ORIGINAL (G0)" : `DERIVATIVE (G${ev.generation})`}
                    </Badge>
                    <Badge variant="slate">{ev.evidence_type}</Badge>
                    <Badge variant="amber">{ev.custody_status}</Badge>
                    {ev.legal_hold && <Badge variant="red">LEGAL HOLD</Badge>}
                    {ev.disposition_status !== "ACTIVE" && ev.disposition_status !== "LEGAL_HOLD" && (
                      <Badge variant="slate">{ev.disposition_status}</Badge>
                    )}
                  </div>
                  <h3 className="text-sm font-semibold text-[#171717] dark:text-white">{ev.title}</h3>
                </div>
                <ModeBadge mode={ev.blockchain_mode} />
              </div>

              <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-[#404040] dark:text-[#C6D0DB]">
                <HashPill hash={ev.sha256_hash} label="SHA-256:" />
                <div className="break-all">
                  Case: <span className="font-mono font-semibold text-[#202020] dark:text-white">{ev.case_number || ev.case_id}</span>
                </div>
                <div className="break-all">
                  File: <span className="font-medium text-[#202020] dark:text-white">{ev.original_filename}</span> ({formatBytes(ev.file_size_bytes)})
                </div>
                <div className="break-words">
                  Location: <span className="font-medium text-[#404040] dark:text-[#CBD5E1]">{ev.storage_location || "Digital Vault"}</span>
                </div>
                <div className="break-words">
                  Custodian: <span className="font-medium text-[#333333] dark:text-[#B99A63]">{ev.current_custodian_name || ev.current_custodian_id}</span>
                </div>
                <div className="text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(ev.created_at)}</div>
              </div>

              <div className="flex flex-wrap items-center gap-2 border-t border-[#EAF0F6] dark:border-[#9CB6D0]/20 pt-2.5">
                <Link
                  to={`/evidence/${ev.id}`}
                  className="inline-flex items-center gap-1.5 rounded-md bg-[#172C4B] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#243E60] dark:bg-[#EAF0F6] dark:text-[#14243D]"
                >
                  <Eye className="h-3.5 w-3.5" /> Inspect &amp; Manage
                </Link>
                <Link
                  to={`/lineage/${ev.id}`}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#9CB6D0] bg-[#EAF0F6] px-2.5 py-1 text-xs font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
                >
                  <GitBranch className="h-3.5 w-3.5" /> Lineage
                </Link>
                <Link
                  to={`/verify?evidenceId=${ev.id}`}
                  className="inline-flex items-center gap-1.5 rounded-md border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-900 hover:bg-emerald-100 dark:border-emerald-500/35 dark:bg-emerald-950/40 dark:text-emerald-200"
                >
                  <ShieldCheck className="h-3.5 w-3.5" /> Verify Hash
                </Link>
                <button
                  type="button"
                  onClick={() => void handleDownload(ev)}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[#C6D0DB] bg-white px-2.5 py-1 text-xs font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
                >
                  <Download className="h-3.5 w-3.5" /> Download
                </button>
              </div>
            </Card>
          ))}

          {totalCount > PAGE_SIZE && (
            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 text-xs text-[#404040] dark:text-[#C6D0DB]">
              <span>
                Showing {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, totalCount)} of {totalCount} records
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={page === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  className="cursor-pointer rounded border border-[#C6D0DB] bg-white px-3 py-1.5 text-[#171717] disabled:opacity-50 dark:border-[#9CB6D0]/30 dark:bg-[#172C4B] dark:text-white"
                >
                  Previous
                </button>
                <span className="px-2 py-1.5 font-mono text-[#262626] dark:text-[#EAF0F6]">
                  Page {page + 1} / {totalPages}
                </span>
                <button
                  type="button"
                  disabled={page + 1 >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                  className="cursor-pointer rounded border border-[#C6D0DB] bg-white px-3 py-1.5 text-[#171717] disabled:opacity-50 dark:border-[#9CB6D0]/30 dark:bg-[#172C4B] dark:text-white"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
