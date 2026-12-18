import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Database,
  FileAudio,
  FileImage,
  FileText,
  FileVideo,
  FolderKanban,
  GitBranch,
  History,
  Lock,
  Menu,
  ShieldAlert,
  ShieldCheck,
  ShieldEllipsis,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { warmBackend } from "../lib/api";

const VAULT_ARTIFACTS = [
  {
    id: "doc",
    label: "Documents",
    ext: "PDF • DOCX • CSV • XLS",
    icon: FileText,
    meta: "Warrants, financial ledgers & forensic reports encrypted with AES-256-GCM.",
    badge: "GEN 0 / DERIV",
  },
  {
    id: "img",
    label: "Images",
    ext: "PNG • JPG • TIFF • BMP",
    icon: FileImage,
    meta: "Scene photography & extracted frames anchored by deterministic SHA-256 digests.",
    badge: "HASH VERIFIED",
  },
  {
    id: "vid",
    label: "Videos",
    ext: "MP4 • MOV • MKV • AVI",
    icon: FileVideo,
    meta: "Dashcam & CCTV captures stored off-chain in integrity-locked vault buckets.",
    badge: "OFF-CHAIN VAULT",
  },
  {
    id: "aud",
    label: "Audio Recordings",
    ext: "WAV • FLAC • M4A • MP3",
    icon: FileAudio,
    meta: "Intercept & interview recordings tracked with timestamped custody logs.",
    badge: "CHAIN SEALED",
  },
] as const;

const RELATIONSHIP_ENTITIES = [
  {
    id: "case",
    title: "Forensic Case Record",
    code: "CASE-2026-014",
    roleTag: "Case Authority",
    summary: "Defines unique case scope, incident metadata, legal hold status, and personnel access control.",
    links: ["Assigned to Lead Investigator", "Governs Original & Derived Exhibits", "Locks Closure Until Custody Clears"],
  },
  {
    id: "investigator",
    title: "Authorized Investigator",
    code: "INV-402 • RBAC",
    roleTag: "Verified Custodian",
    summary: "Authenticated via JWT & backend RBAC with PostgreSQL Row-Level Security isolating unrelated cases.",
    links: ["Acquires Original Evidence", "Initiates & Acknowledges Transfers", "Runs Independent Verification Checks"],
  },
  {
    id: "original",
    title: "Original Evidence",
    code: "EVD-001 • GEN 0",
    roleTag: "Immutable Baseline",
    summary: "Encrypted off-chain artifact protected against overwrites; baseline SHA-256 recorded immutably.",
    links: ["Never Overwritten by Derivatives", "Protected Under Legal Hold", "Spawns Tracked Child Artifacts"],
  },
  {
    id: "derivative",
    title: "Derivative Artifact",
    code: "EVD-001-D01 • GEN 1+",
    roleTag: "Lineage Version",
    summary: "Preserves extracted exports or reports alongside Parent Hash, Child Hash, tool version, and analyst.",
    links: ["Versioned Without Overwriting", "Linked in Provenance DAG", "Exportable as PDF Audit Certificate"],
  },
] as const;

const LOWER_FEATURES = [
  {
    icon: Database,
    title: "Secure Evidence Storage",
    desc: "Off-chain AES-256-GCM encryption inside isolated MinIO vaults with immutable original baselines.",
  },
  {
    icon: ShieldCheck,
    title: "SHA-256 Integrity Verification",
    desc: "Recompute cryptographic digests on uploaded or stored copies to confirm exact MATCH status.",
  },
  {
    icon: History,
    title: "Chain of Custody",
    desc: "Tracked handoffs requiring receiver identity validation, location logging, and formal acknowledgement.",
  },
  {
    icon: ShieldAlert,
    title: "Evidence Tamper Detection",
    desc: "Immediate divergence flagging and controlled isolated copy tamper drills protecting source files.",
  },
  {
    icon: Activity,
    title: "Complete Audit Trail",
    desc: "Append-only VIEW, DOWNLOAD, DERIVE, TRANSFER, and EXPORT records with Fabric ledger receipts.",
  },
];

const WORKFLOW_STEPS = [
  { step: "01", label: "Register", desc: "Ingest digital artifacts into a case and seal SHA-256 baselines." },
  { step: "02", label: "Preserve", desc: "Encrypt bytes with AES-256-GCM and protect originals off-chain." },
  { step: "03", label: "Verify", desc: "Recompute hashes anytime to confirm zero unrecorded alterations." },
  { step: "04", label: "Track", desc: "Follow lineage generations, custody handoffs, and audit certificates." },
];

export function LandingPage() {
  const { user } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    void warmBackend();
  }, []);
  const [activeArtifact, setActiveArtifact] = useState<string>("doc");
  const [activeNodeId, setActiveNodeId] = useState<string>("original");

  const selectedArtifact = VAULT_ARTIFACTS.find((a) => a.id === activeArtifact) || VAULT_ARTIFACTS[0];
  const selectedEntity = RELATIONSHIP_ENTITIES.find((r) => r.id === activeNodeId) || RELATIONSHIP_ENTITIES[2];

  const topNavLinks = [
    { label: "Home", to: "/" },
    { label: "Dashboard", to: "/dashboard" },
    { label: "Cases", to: "/cases" },
    { label: "Evidence", to: "/evidence" },
    { label: "Verification", to: "/verify" },
    { label: "About", to: "#about", isAnchor: true },
  ];

  return (
    <div className="min-h-screen et-blue-white-blue-canvas text-white overflow-x-clip">
      {/* Upper Navigation Bar over Deep Navy Ribbed Glass */}
      <header className="sticky top-0 z-40 border-b border-white/12 bg-[#14243D]/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 sm:px-8 py-3.5">
          <Link to="/" className="flex items-center gap-2.5 shrink-0">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-white/10 border border-[#B99A63]/60 shadow-sm">
              <ShieldEllipsis className="h-5 w-5 text-white" />
            </div>
            <div>
              <span className="text-sm sm:text-base font-bold tracking-wide text-white">
                EVIDENCE<span className="text-[#9CB6D0]">TRACE</span>
              </span>
              <span className="hidden sm:block text-[10px] uppercase tracking-widest text-[#B99A63]">
                Forensic Provenance
              </span>
            </div>
          </Link>

          <nav className="hidden lg:flex items-center gap-6 text-xs font-medium text-[#C6D0DB]" aria-label="Primary landing navigation">
            {topNavLinks.map((item) =>
              item.isAnchor ? (
                <a key={item.label} href={item.to} className="hover:text-white transition">
                  {item.label}
                </a>
              ) : (
                <Link key={item.label} to={item.to} className="hover:text-white transition">
                  {item.label}
                </Link>
              )
            )}
          </nav>

          <div className="flex items-center gap-2 sm:gap-2.5">
            {user ? (
              <Link
                to="/dashboard"
                className="inline-flex items-center gap-1.5 rounded-lg bg-white px-3.5 sm:px-4 py-2 text-xs sm:text-sm font-semibold text-[#14243D] shadow-sm transition hover:bg-[#EAF0F6]"
              >
                Access Dashboard <ArrowRight className="h-4 w-4" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="rounded-lg border border-[#C6D0DB]/35 bg-white/5 px-3 sm:px-4 py-2 text-xs sm:text-sm font-medium text-white transition hover:bg-white/15"
                >
                  Login
                </Link>
                <Link
                  to="/register"
                  className="hidden sm:inline-flex items-center gap-1.5 rounded-lg bg-white px-4 py-2 text-xs sm:text-sm font-semibold text-[#14243D] shadow-sm transition hover:bg-[#EAF0F6]"
                >
                  Get Started
                </Link>
              </>
            )}
            <button
              type="button"
              onClick={() => setMobileMenuOpen((v) => !v)}
              className="lg:hidden rounded-lg border border-white/20 bg-white/10 p-2 text-white hover:bg-white/20"
              aria-label="Toggle public navigation menu"
            >
              {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {mobileMenuOpen && (
          <div className="lg:hidden border-t border-white/10 bg-[#14243D] px-4 py-3 space-y-1.5 text-sm">
            {topNavLinks.map((item) =>
              item.isAnchor ? (
                <a
                  key={item.label}
                  href={item.to}
                  onClick={() => setMobileMenuOpen(false)}
                  className="block rounded-lg px-3 py-2 text-[#EAF0F6] hover:bg-white/10"
                >
                  {item.label}
                </a>
              ) : (
                <Link
                  key={item.label}
                  to={item.to}
                  onClick={() => setMobileMenuOpen(false)}
                  className="block rounded-lg px-3 py-2 text-[#EAF0F6] hover:bg-white/10"
                >
                  {item.label}
                </Link>
              )
            )}
            {!user && (
              <Link
                to="/register"
                onClick={() => setMobileMenuOpen(false)}
                className="block rounded-lg bg-white px-3 py-2 text-center font-semibold text-[#14243D]"
              >
                Get Started
              </Link>
            )}
          </div>
        )}
      </header>

      <main>
        {/* UPPER SECTION: Deep Navy Blue (#172C4B / #14243D) Hero + Floating Translucent Glass Panels */}
        <section className="mx-auto max-w-7xl px-4 sm:px-8 pt-10 sm:pt-16 pb-16 sm:pb-24">
          <div className="grid gap-10 lg:grid-cols-12 items-center">
            <div className="lg:col-span-7 min-w-0 space-y-6">
              <div className="inline-flex items-center gap-2 rounded-full border border-[#B99A63]/50 bg-white/10 px-3.5 py-1 text-xs font-medium text-[#EAF0F6] backdrop-blur-sm">
                <span className="h-1.5 w-1.5 rounded-full bg-[#B99A63]" />
                Digital Forensic Provenance &amp; Derivative Lineage Architecture
              </div>

              <h1 className="text-3xl sm:text-5xl lg:text-[3.25rem] font-bold tracking-tight text-white leading-[1.12]">
                Every piece of evidence.
                <br />
                Every action.
                <br />
                <span className="text-[#9CB6D0]">Accounted for.</span>
              </h1>

              <p className="text-base sm:text-lg text-[#C6D0DB] max-w-2xl leading-relaxed">
                A secure digital forensic evidence management platform designed to preserve evidence integrity, ensure
                accountability and maintain a transparent chain of custody.
              </p>

              <div className="flex flex-wrap gap-3 pt-2">
                <a
                  href="#vault-showcase"
                  className="inline-flex items-center justify-center gap-2 rounded-lg bg-white px-5 py-3 text-sm font-semibold text-[#14243D] shadow-md transition hover:bg-[#EAF0F6]"
                >
                  Explore Platform
                  <ArrowRight className="h-4 w-4 text-[#172C4B]" />
                </a>
                <Link
                  to={user ? "/dashboard" : "/login"}
                  className="inline-flex items-center justify-center gap-2 rounded-lg border border-[#C6D0DB]/45 bg-[#172C4B]/70 px-5 py-3 text-sm font-semibold text-white backdrop-blur-sm transition hover:bg-white/15"
                >
                  Access Dashboard
                </Link>
              </div>
            </div>

            {/* Floating Translucent Glass Panels on Right Side */}
            <div className="lg:col-span-5 min-w-0">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                <div className="et-glass-navy et-float-1 rounded-2xl p-4 sm:p-5 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[#C6D0DB]">
                      Active Investigations
                    </span>
                    <FolderKanban className="h-4 w-4 text-[#B99A63]" />
                  </div>
                  <div className="text-2xl font-bold text-white">Case Isolated</div>
                  <div className="text-xs text-[#9CB6D0]">PostgreSQL RLS &amp; Role Scope</div>
                  <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
                    <div className="h-full w-4/5 rounded-full bg-[#9CB6D0]" />
                  </div>
                </div>

                <div className="et-glass-navy et-float-2 rounded-2xl p-4 sm:p-5 space-y-2.5 sm:translate-y-4">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[#C6D0DB]">
                      Registered Evidence
                    </span>
                    <Lock className="h-4 w-4 text-[#9CB6D0]" />
                  </div>
                  <div className="text-2xl font-bold text-white">AES-256-GCM</div>
                  <div className="text-xs text-[#9CB6D0]">Encrypted Off-Chain Storage</div>
                  <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
                    <div className="h-full w-full rounded-full bg-white/75" />
                  </div>
                </div>

                <div className="et-glass-navy et-float-2 rounded-2xl p-4 sm:p-5 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[#C6D0DB]">
                      Verified Evidence
                    </span>
                    <ShieldCheck className="h-4 w-4 text-[#B99A63]" />
                  </div>
                  <div className="text-2xl font-bold text-white">SHA-256</div>
                  <div className="text-xs text-[#9CB6D0]">Deterministic Hash Baseline</div>
                  <div className="inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/10 px-2.5 py-0.5 font-mono text-[10px] text-white">
                    <CheckCircle2 className="h-3 w-3 text-[#B99A63]" /> VERIFIED / MATCH
                  </div>
                </div>

                <div className="et-glass-navy et-float-1 rounded-2xl p-4 sm:p-5 space-y-2.5 sm:translate-y-4">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[#C6D0DB]">
                      Recent Activity
                    </span>
                    <Activity className="h-4 w-4 text-[#9CB6D0]" />
                  </div>
                  <div className="space-y-1.5 font-mono text-[11px] text-[#EAF0F6]">
                    <div className="flex items-center justify-between border-b border-white/10 pb-1">
                      <span>REGISTER</span>
                      <span className="text-[#B99A63]">Anchored</span>
                    </div>
                    <div className="flex items-center justify-between border-b border-white/10 pb-1">
                      <span>TRANSFER</span>
                      <span className="text-[#9CB6D0]">Signed</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span>EXPORT</span>
                      <span className="text-white/80">Audited</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* MIDDLE LUMINOUS SOFT-WHITE SECTION (#F6F8FB / #FFFFFF / #EAF0F6): 3D Digital Vault + Relationship Visualization */}
        <section id="vault-showcase" className="mx-auto max-w-7xl px-4 sm:px-8 py-12 sm:py-16 space-y-14">
          <div className="rounded-3xl border border-[#C6D0DB] bg-white/90 p-5 sm:p-10 shadow-[0_24px_60px_rgba(20,36,61,0.12)] backdrop-blur-md">
            <div className="grid gap-10 lg:grid-cols-12 items-center">
              {/* Signature 3D Digital Evidence Vault Representation */}
              <div className="lg:col-span-6 min-w-0 space-y-5">
                <div className="space-y-2">
                  <div className="inline-flex items-center gap-2 text-xs font-mono uppercase tracking-widest text-[#404040]">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#B99A63]" />
                    Signature Architecture
                  </div>
                  <h2 className="text-2xl sm:text-3xl font-bold text-[#171717]">
                    3D Digital Evidence Vault
                  </h2>
                  <p className="text-sm text-[#333333] leading-relaxed">
                    Every original exhibit and derived examination file is sealed inside layered AES-256 encryption with
                    deterministic SHA-256 verification and preserved off-chain storage references.
                  </p>
                </div>

                {/* Layered 3D Vault Scene */}
                <div className="relative rounded-2xl border border-[#C6D0DB] bg-gradient-to-br from-[#F6F8FB] via-[#FFFFFF] to-[#EAF0F6] p-5 sm:p-6 shadow-inner overflow-hidden">
                  {/* Architectural pedestal lighting & grid lines */}
                  <div
                    className="pointer-events-none absolute inset-0 opacity-45"
                    style={{
                      backgroundImage:
                        "repeating-linear-gradient(90deg, rgba(23,44,75,0.04) 0px, rgba(23,44,75,0.04) 1px, transparent 1px, transparent 10px)",
                    }}
                  />
                  <div className="relative flex flex-col items-center justify-center py-4 space-y-5">
                    {/* 3D Layered Cryptographic Chamber */}
                    <div className="relative flex items-center justify-center">
                      <div className="h-32 w-44 sm:w-52 rounded-2xl bg-[#172C4B]/12 blur-md translate-y-4" />
                      <div className="absolute -translate-y-2 -translate-x-2 h-28 w-44 sm:w-48 rounded-2xl border border-[#9CB6D0]/50 bg-[#EAF0F6]/90 shadow-lg" />
                      <div className="relative h-28 w-44 sm:w-48 rounded-2xl border border-[#172C4B]/30 bg-gradient-to-br from-[#172C4B] to-[#243E60] p-4 text-white shadow-[0_20px_35px_rgba(20,36,61,0.28)] flex flex-col justify-between">
                        <div className="flex items-center justify-between">
                          <span className="font-mono text-[10px] uppercase tracking-widest text-[#C6D0DB]">
                            AES-256 Vault
                          </span>
                          <span className="h-2.5 w-2.5 rounded-full bg-[#B99A63] ring-4 ring-[#B99A63]/20" />
                        </div>
                        <div className="flex items-center gap-2.5">
                          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-white/10 border border-white/20">
                            <Lock className="h-4 w-4 text-[#B99A63]" />
                          </div>
                          <div>
                            <div className="text-xs font-semibold text-white">Protected Chamber</div>
                            <div className="font-mono text-[10px] text-[#EAF0F6]">SHA-256 Anchored</div>
                          </div>
                        </div>
                      </div>
                    </div>

                    {/* Floating Representations: Documents, Images, Videos, Audio Recordings */}
                    <div className="grid w-full grid-cols-2 gap-2.5 sm:gap-3">
                      {VAULT_ARTIFACTS.map((art) => {
                        const Icon = art.icon;
                        const selected = activeArtifact === art.id;
                        return (
                          <button
                            key={art.id}
                            type="button"
                            onClick={() => setActiveArtifact(art.id)}
                            className={`text-left cursor-pointer rounded-xl border p-3 transition shadow-sm ${
                              selected
                                ? "border-[#172C4B] bg-[#172C4B] text-white shadow-md -translate-y-0.5"
                                : "border-[#C6D0DB] bg-white/95 text-[#171717] hover:border-[#243E60]"
                            }`}
                          >
                            <div className="flex items-center justify-between gap-1.5">
                              <Icon className={`h-4 w-4 shrink-0 ${selected ? "text-[#B99A63]" : "text-[#171717]"}`} />
                              <span
                                className={`font-mono text-[9px] uppercase tracking-wider px-1.5 py-0.5 rounded ${
                                  selected
                                    ? "bg-white/15 text-[#EAF0F6]"
                                    : "bg-[#EAF0F6] text-[#171717]"
                                }`}
                              >
                                {art.badge}
                              </span>
                            </div>
                            <div className="mt-2 text-xs font-semibold">{art.label}</div>
                            <div className={`text-[10px] font-mono ${selected ? "text-[#C6D0DB]" : "text-[#404040]"}`}>
                              {art.ext}
                            </div>
                          </button>
                        );
                      })}
                    </div>

                    <div className="w-full rounded-xl border border-[#C6D0DB] bg-white/95 px-3.5 py-2.5 text-xs text-[#333333]">
                      <span className="font-semibold text-[#171717]">{selectedArtifact.label}:</span>{" "}
                      {selectedArtifact.meta}
                    </div>
                  </div>
                </div>
              </div>

              {/* Interactive Evidence Relationship Visualization */}
              <div className="lg:col-span-6 min-w-0 space-y-5">
                <div className="space-y-2">
                  <div className="inline-flex items-center gap-2 text-xs font-mono uppercase tracking-widest text-[#404040]">
                    <GitBranch className="h-3.5 w-3.5 text-[#7A5E2E]" />
                    Interactive Relationship Map
                  </div>
                  <h2 className="text-2xl sm:text-3xl font-bold text-[#171717]">
                    Cases, Investigators &amp; Evidence Lineage
                  </h2>
                  <p className="text-sm text-[#333333] leading-relaxed">
                    Select any entity below to inspect how case governance, verified investigators, immutable original
                    acquisitions, and versioned derivative artifacts stay cryptographically connected.
                  </p>
                </div>

                <div className="rounded-2xl border border-[#C6D0DB] bg-[#F6F8FB] p-4 sm:p-5 space-y-4">
                  {/* Interactive Node Topology */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {RELATIONSHIP_ENTITIES.map((node, idx) => {
                      const active = activeNodeId === node.id;
                      return (
                        <button
                          key={node.id}
                          type="button"
                          onClick={() => setActiveNodeId(node.id)}
                          className={`text-left cursor-pointer rounded-xl border p-3.5 transition ${
                            active
                              ? "border-[#B99A63] bg-white shadow-[0_8px_22px_rgba(23,44,75,0.12)] ring-1 ring-[#B99A63]/40"
                              : "border-[#C6D0DB] bg-white/85 hover:border-[#243E60]"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[#404040]">
                              0{idx + 1} • {node.roleTag}
                            </span>
                            {active && <span className="h-2 w-2 rounded-full bg-[#B99A63]" />}
                          </div>
                          <div className="mt-1 text-sm font-semibold text-[#171717]">{node.title}</div>
                          <div className="mt-0.5 font-mono text-[11px] text-[#202020]">{node.code}</div>
                        </button>
                      );
                    })}
                  </div>

                  {/* Active Node Details Panel */}
                  <div className="rounded-xl border border-[#9CB6D0]/70 bg-white p-4 space-y-3 shadow-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAF0F6] pb-2.5">
                      <div>
                        <span className="font-mono text-[11px] text-[#7A5E2E] font-semibold">
                          {selectedEntity.code}
                        </span>
                        <h3 className="text-sm font-bold text-[#171717]">{selectedEntity.title}</h3>
                      </div>
                      <span className="rounded-full bg-[#EAF0F6] px-2.5 py-0.5 text-[11px] font-medium text-[#171717]">
                        {selectedEntity.roleTag}
                      </span>
                    </div>
                    <p className="text-xs text-[#333333] leading-relaxed">{selectedEntity.summary}</p>
                    <div className="flex flex-wrap gap-2">
                      {selectedEntity.links.map((l) => (
                        <span
                          key={l}
                          className="inline-flex items-center gap-1 rounded-md border border-[#C6D0DB] bg-[#F6F8FB] px-2 py-1 text-[11px] text-[#171717]"
                        >
                          <CheckCircle2 className="h-3 w-3 text-[#172C4B]" />
                          {l}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Workflow Strip inside Luminous Middle Band: Register -> Preserve -> Verify -> Track */}
            <div className="mt-10 border-t border-[#C6D0DB] pt-8">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-5">
                <div className="text-xs font-mono uppercase tracking-widest text-[#404040]">
                  Operational Chain Overview
                </div>
                <div className="text-xs font-semibold text-[#171717]">
                  Register → Preserve → Verify → Track
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {WORKFLOW_STEPS.map((st) => (
                  <div key={st.step} className="rounded-xl border border-[#C6D0DB] bg-[#F6F8FB] p-4 space-y-1.5">
                    <div className="font-mono text-xs font-bold text-[#7A5E2E]">STEP {st.step}</div>
                    <div className="text-sm font-bold text-[#171717]">{st.label}</div>
                    <p className="text-xs text-[#404040] leading-relaxed">{st.desc}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* LOWER SECTION: Steel Blue / Deep Blue (#243E60 -> #1D3453) with 5 Evenly Spaced Horizontal Feature Strip + Thin Dividers */}
        <section id="about" className="border-t border-white/15 bg-[#1D3453]/70 backdrop-blur-sm">
          <div className="mx-auto max-w-7xl px-4 sm:px-8 py-12 sm:py-16 space-y-10">
            {/* 5-Column Feature Strip with Thin Hairline Dividers */}
            <div className="rounded-2xl border border-white/15 bg-[#14243D]/45 backdrop-blur-md">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 divide-y lg:divide-y-0 lg:divide-x divide-white/15">
                {LOWER_FEATURES.map((feat) => {
                  const Icon = feat.icon;
                  return (
                    <div key={feat.title} className="p-5 sm:p-6 space-y-2.5 transition hover:bg-white/[0.04]">
                      <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#B99A63]/40 bg-white/10">
                        <Icon className="h-4 w-4 text-[#EAF0F6]" />
                      </div>
                      <h3 className="text-sm font-semibold text-white">{feat.title}</h3>
                      <p className="text-xs text-[#C6D0DB] leading-relaxed">{feat.desc}</p>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Security & 4-Role Accountability Highlight */}
            <div className="flex flex-wrap items-center justify-between gap-6 rounded-2xl border border-white/15 bg-white/[0.06] px-6 py-6">
              <div className="space-y-1.5 max-w-2xl">
                <div className="inline-flex items-center gap-2 text-xs font-mono uppercase tracking-wider text-[#B99A63]">
                  <Users className="h-3.5 w-3.5" /> Role-Based Forensic Access Control
                </div>
                <p className="text-sm text-[#EAF0F6]">
                  Enforces strict server-side separation across{" "}
                  <strong className="text-white">Police Officer</strong>,{" "}
                  <strong className="text-white">Forensic Investigator</strong>,{" "}
                  <strong className="text-white">Senior Investigator</strong>, and{" "}
                  <strong className="text-white">Administrator</strong> permissions.
                </p>
              </div>
              <div className="flex flex-wrap gap-3">
                <Link
                  to={user ? "/dashboard" : "/register"}
                  className="inline-flex items-center gap-2 rounded-lg bg-white px-4 py-2.5 text-xs sm:text-sm font-semibold text-[#14243D] hover:bg-[#EAF0F6]"
                >
                  {user ? "Open Dashboard" : "Get Started"} <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  to="/login"
                  className="inline-flex items-center gap-2 rounded-lg border border-white/30 px-4 py-2.5 text-xs sm:text-sm font-medium text-white hover:bg-white/10"
                >
                  Sign In
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-white/15 bg-[#14243D] py-8 px-4 sm:px-8">
        <div className="mx-auto max-w-7xl flex flex-wrap items-center justify-between gap-4 text-xs text-[#C6D0DB]">
          <div>
            <span className="font-semibold text-white">EvidenceTrace</span> — Every piece of evidence. Every action. Accounted for.
          </div>
          <div className="flex items-center gap-5">
            <Link to="/login" className="hover:text-white">Login</Link>
            <Link to="/privacy" className="hover:text-white">Privacy Policy</Link>
            <Link to="/terms" className="hover:text-white">Terms &amp; Conditions</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
