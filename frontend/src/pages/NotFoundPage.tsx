import { Link } from "react-router-dom";
import { FileQuestion } from "lucide-react";

export function NotFoundPage() {
  return (
    <div className="min-h-screen et-auth-backdrop flex items-center justify-center p-4 sm:p-6">
      <div className="max-w-md w-full rounded-2xl border border-[#C6D0DB] bg-white/95 p-6 sm:p-8 text-center space-y-4 shadow-[0_24px_60px_rgba(20,36,61,0.25)]">
        <FileQuestion className="mx-auto h-12 w-12 text-[#172C4B]" />
        <div className="font-mono text-xs uppercase tracking-widest text-[#7A5E2E] font-semibold">HTTP 404</div>
        <h1 className="text-2xl font-bold text-[#171717]">Artifact Route Not Found</h1>
        <p className="text-sm text-[#404040]">
          The requested EvidenceTrace path does not exist or has been relocated.
        </p>
        <div className="pt-2 flex flex-wrap justify-center gap-3">
          <Link to="/dashboard" className="rounded-lg bg-[#172C4B] px-4 py-2 text-sm font-semibold text-white hover:bg-[#243E60]">
            Go to Dashboard
          </Link>
          <Link to="/" className="rounded-lg border border-[#C6D0DB] px-4 py-2 text-sm text-[#171717] hover:border-[#172C4B]">
            Home
          </Link>
        </div>
      </div>
    </div>
  );
}
