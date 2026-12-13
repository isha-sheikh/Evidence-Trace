import React from "react";
import { AlertTriangle } from "lucide-react";
import { trackError } from "../lib/analytics";

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || "Unexpected rendering error" };
  }

  componentDidCatch(error: Error): void {
    trackError("react_error_boundary", window.location.pathname, { message: error.message });
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen items-center justify-center et-blue-white-blue-canvas p-6">
          <div className="forensic-card max-w-md rounded-xl p-6 text-center">
            <AlertTriangle className="mx-auto mb-3 h-10 w-10 text-[#B99A63]" />
            <h1 className="text-lg font-semibold text-[#14243D]">Application Error Captured</h1>
            <p className="mt-2 text-sm text-[#243E60]">{this.state.message}</p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="mt-5 cursor-pointer rounded-lg bg-[#172C4B] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#243E60]"
            >
              Reload Workspace
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
