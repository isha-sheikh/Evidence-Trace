import { Link } from "react-router-dom";
import { FileQuestion } from "lucide-react";

export function NotFoundPage() {
  return (
    <div className="min-h-screen bg-[#050a14] forensic-grid-bg flex items-center justify-center p-6">
      <div className="forensic-card max-w-md w-full rounded-2xl p-8 text-center space-y-4">
        <FileQuestion className="mx-auto h-12 w-12 text-cyan-400" />
        <div className="font-mono text-xs uppercase tracking-widest text-cyan-400">HTTP 404</div>
        <h1 className="text-2xl font-bold text-white">Artifact Route Not Found</h1>
        <p className="text-sm text-slate-400">
          The requested EvidenceTrace path does not exist or has been relocated.
        </p>
        <div className="pt-2 flex justify-center gap-3">
          <Link to="/dashboard" className="rounded-lg bg-cyan-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-cyan-400">
            Go to Dashboard
          </Link>
          <Link to="/" className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-200 hover:border-cyan-400">
            Home
          </Link>
        </div>
      </div>
    </div>
  );
}
