import { Link } from "react-router-dom";
import {
  ArrowRight,
  Blocks,
  FileCheck2,
  GitBranch,
  Lock,
  ShieldCheck,
  ShieldEllipsis,
  Users,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";

const FEATURES = [
  {
    icon: Lock,
    title: "Off-Chain AES-256 Vault + SHA-256",
    desc: "Original forensic artifacts are encrypted with AES-256-GCM inside MinIO while SHA-256 digests anchor on-chain.",
  },
  {
    icon: GitBranch,
    title: "Multi-Generation Derivative Lineage",
    desc: "Link extractions, filtered exports, and forensic reports to their parent evidence with Parent Hash + Child Hash + Operation.",
  },
  {
    icon: Users,
    title: "Tamper-Evident Chain of Custody",
    desc: "Chronological transfer records with sender, receiver, location, purpose, and mandatory cryptographic acknowledgement.",
  },
  {
    icon: FileCheck2,
    title: "Granular 5-Action Access Audit",
    desc: "Separately record VIEW, DOWNLOAD, DERIVE, TRANSFER, and EXPORT events for every digital artifact.",
  },
  {
    icon: ShieldCheck,
    title: "Independent Integrity Verification",
    desc: "Upload any evidence copy to recompute SHA-256 and receive an objective VERIFIED / MATCH or MISMATCH verdict.",
  },
  {
    icon: Blocks,
    title: "Hyperledger Fabric Audit Ledger",
    desc: "Immutable chaincode transactions with explicit differentiation between live Fabric network and dev simulation.",
  },
];

export function LandingPage() {
  const { user } = useAuth();

  return (
    <div className="min-h-screen bg-[#050a14] text-slate-100 forensic-grid-bg">
      <header className="border-b border-cyan-500/15 bg-[#050a14]/85 backdrop-blur-md sticky top-0 z-30">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 sm:px-8 py-4">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-cyan-500/25 to-teal-500/20 border border-cyan-400/40">
              <ShieldEllipsis className="h-5 w-5 text-cyan-300" />
            </div>
            <div>
              <span className="text-base font-bold tracking-wide text-white">
                EVIDENCE<span className="text-cyan-400">TRACE</span>
              </span>
            </div>
          </Link>
          <div className="flex items-center gap-3">
            {user ? (
              <Link
                to="/dashboard"
                className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-cyan-400"
              >
                Open Dashboard <ArrowRight className="h-4 w-4" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-medium text-slate-200 transition hover:border-cyan-400/50 hover:text-cyan-200"
                >
                  Sign In
                </Link>
                <Link
                  to="/register"
                  className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-cyan-500 to-teal-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:brightness-110"
                >
                  Create Investigator Account
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 sm:px-8 py-14 sm:py-20 space-y-20">
        <section className="grid gap-10 lg:grid-cols-12 items-center">
          <div className="lg:col-span-7 space-y-6">
            <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3.5 py-1 text-xs font-medium text-cyan-300">
              Blockchain-Based Digital Evidence Provenance &amp; Derivative Lineage
            </div>
            <h1 className="text-3xl sm:text-5xl font-bold tracking-tight text-white leading-tight">
              Trace every evidence transformation.{" "}
              <span className="bg-gradient-to-r from-cyan-400 to-teal-300 bg-clip-text text-transparent">
                Verify every digital artifact.
              </span>
            </h1>
            <p className="text-base sm:text-lg text-slate-300 max-w-2xl leading-relaxed">
              EvidenceTrace combines AES-256-GCM encrypted off-chain storage in MinIO, PostgreSQL Row-Level Security,
              SHA-256 verification, and Hyperledger Fabric chaincode to preserve unbroken provenance from original
              acquisition through every derivative forensic report.
            </p>
            <div className="flex flex-wrap gap-3 pt-2">
              <Link
                to={user ? "/dashboard" : "/register"}
                className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-5 py-3 text-sm font-semibold text-slate-950 transition hover:bg-cyan-400"
              >
                {user ? "Go to Forensic Workspace" : "Start Investigation"}
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                to="/login"
                className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/30 bg-slate-900/80 px-5 py-3 text-sm font-medium text-cyan-200 transition hover:border-cyan-400/60"
              >
                Sign In to Existing Lab
              </Link>
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="forensic-card forensic-card-glow rounded-2xl p-6 space-y-4">
              <div className="text-xs font-mono uppercase tracking-wider text-cyan-400">
                Provenance Graph Model
              </div>
              <div className="space-y-3">
                <div className="rounded-lg border border-teal-500/30 bg-slate-950/80 p-3.5">
                  <div className="flex items-center justify-between text-xs font-mono text-teal-300">
                    <span>EVD-001 • GEN 0</span>
                    <span>ORIGINAL</span>
                  </div>
                  <div className="mt-1 text-sm font-semibold text-white">Mobile Forensic Image (.dd)</div>
                  <div className="mt-1 font-mono text-[11px] text-slate-400">SHA-256: 8f4c2a1d9b7e6d3f...e2a71c9b</div>
                </div>
                <div className="flex justify-center">
                  <div className="h-5 w-px bg-cyan-500/50" />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-lg border border-cyan-500/25 bg-slate-950/80 p-3">
                    <div className="font-mono text-[11px] text-cyan-300">EVD-001-D01 • G1</div>
                    <div className="mt-0.5 text-xs font-semibold text-white">Image Extraction</div>
                    <div className="mt-1 text-[11px] text-slate-400">Op: Extract Media</div>
                  </div>
                  <div className="rounded-lg border border-cyan-500/25 bg-slate-950/80 p-3">
                    <div className="font-mono text-[11px] text-cyan-300">EVD-001-D02 • G1</div>
                    <div className="mt-0.5 text-xs font-semibold text-white">Chat Log Export</div>
                    <div className="mt-1 text-[11px] text-slate-400">Op: Parse SQLite</div>
                  </div>
                </div>
                <div className="flex justify-center">
                  <div className="h-5 w-px bg-cyan-500/50" />
                </div>
                <div className="rounded-lg border border-cyan-400/35 bg-slate-950/90 p-3.5">
                  <div className="flex items-center justify-between text-xs font-mono text-cyan-300">
                    <span>EVD-001-D03 • GEN 2</span>
                    <span className="text-emerald-400">VERIFIED / MATCH</span>
                  </div>
                  <div className="mt-1 text-sm font-semibold text-white">Court Forensic Analysis Report</div>
                  <div className="mt-1 font-mono text-[11px] text-slate-400">Parent Hash + Child Hash + User + Timestamp</div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="space-y-8">
          <div className="text-center space-y-2">
            <h2 className="text-2xl sm:text-3xl font-bold text-white">Complete Digital Forensics Architecture</h2>
            <p className="text-sm sm:text-base text-slate-400 max-w-2xl mx-auto">
              Every module enforces server-side RBAC, PostgreSQL Row-Level Security, and cryptographic auditability.
            </p>
          </div>
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f) => {
              const Icon = f.icon;
              return (
                <div key={f.title} className="forensic-card rounded-xl p-6 space-y-3 transition hover:border-cyan-400/35">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-cyan-500/15 border border-cyan-500/30">
                    <Icon className="h-5 w-5 text-cyan-300" />
                  </div>
                  <h3 className="text-base font-semibold text-white">{f.title}</h3>
                  <p className="text-sm text-slate-400 leading-relaxed">{f.desc}</p>
                </div>
              );
            })}
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-800/80 py-8 px-4 sm:px-8">
        <div className="mx-auto max-w-7xl flex flex-wrap items-center justify-between gap-4 text-xs text-slate-400">
          <div>EvidenceTrace — From original evidence to final report, every transformation remains traceable.</div>
          <div className="flex items-center gap-4">
            <Link to="/privacy" className="hover:text-cyan-300">Privacy Policy</Link>
            <Link to="/terms" className="hover:text-cyan-300">Terms &amp; Conditions</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
