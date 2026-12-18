import React, { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { LoadingState } from "./components/ui/Primitives";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { trackEvent } from "./lib/analytics";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { RegisterPage } from "./pages/RegisterPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { VerifyEmailPage } from "./pages/VerifyEmailPage";
import { normalizeRole } from "./lib/roles";
import type { UserRole } from "./types";

const AdminUsersPage = lazy(() => import("./pages/AdminUsersPage").then((m) => ({ default: m.AdminUsersPage })));
const AuditLogsPage = lazy(() => import("./pages/AuditLogsPage").then((m) => ({ default: m.AuditLogsPage })));
const BlockchainPage = lazy(() => import("./pages/BlockchainPage").then((m) => ({ default: m.BlockchainPage })));
const CasesPage = lazy(() => import("./pages/CasesPage").then((m) => ({ default: m.CasesPage })));
const CustodyPage = lazy(() => import("./pages/CustodyPage").then((m) => ({ default: m.CustodyPage })));
const DashboardPage = lazy(() => import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const EvidenceDetailPage = lazy(() =>
  import("./pages/EvidenceDetailPage").then((m) => ({ default: m.EvidenceDetailPage }))
);
const EvidenceRegisterPage = lazy(() =>
  import("./pages/EvidenceRegisterPage").then((m) => ({ default: m.EvidenceRegisterPage }))
);
const EvidenceVaultPage = lazy(() =>
  import("./pages/EvidenceVaultPage").then((m) => ({ default: m.EvidenceVaultPage }))
);
const IntegrityVerifyPage = lazy(() =>
  import("./pages/IntegrityVerifyPage").then((m) => ({ default: m.IntegrityVerifyPage }))
);
const LineagePage = lazy(() => import("./pages/LineagePage").then((m) => ({ default: m.LineagePage })));
const NotificationsApprovalsPage = lazy(() =>
  import("./pages/NotificationsApprovalsPage").then((m) => ({ default: m.NotificationsApprovalsPage }))
);
const PrivacyPage = lazy(() => import("./pages/PrivacyPage").then((m) => ({ default: m.PrivacyPage })));
const SettingsPage = lazy(() => import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage })));
const TermsPage = lazy(() => import("./pages/TermsPage").then((m) => ({ default: m.TermsPage })));

function RouteTracker() {
  const location = useLocation();
  useEffect(() => {
    trackEvent("page_view", location.pathname);
  }, [location.pathname]);
  return null;
}

function ProtectedRoute({
  children,
  roles,
}: {
  children: React.ReactNode;
  roles?: UserRole[];
}) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) {
    return (
      <div className="min-h-screen et-ribbed-workspace flex items-center justify-center">
        <LoadingState message="Validating session..." />
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace state={{ from: `${location.pathname}${location.search}` }} />;
  if (roles && !roles.includes(normalizeRole(user.role))) return <Navigate to="/dashboard" replace />;
  return <>{children}</>;
}

export function App() {
  return (
    <ErrorBoundary>
      <AuthProvider>
        <ThemeProvider>
          <BrowserRouter>
          <RouteTracker />
          <Suspense
            fallback={
              <div className="min-h-screen et-ribbed-workspace flex items-center justify-center">
                <LoadingState message="Loading module..." />
              </div>
            }
          >
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />
            <Route path="/reset-password" element={<ResetPasswordPage />} />
            <Route path="/verify-email" element={<VerifyEmailPage />} />
            <Route path="/privacy" element={<PrivacyPage />} />
            <Route path="/terms" element={<TermsPage />} />

            <Route path="/dashboard" element={<ProtectedRoute><DashboardPage /></ProtectedRoute>} />
            <Route path="/cases" element={<ProtectedRoute><CasesPage /></ProtectedRoute>} />
            <Route path="/evidence" element={<ProtectedRoute><EvidenceVaultPage /></ProtectedRoute>} />
            <Route
              path="/evidence/register"
              element={
                <ProtectedRoute roles={["Administrator", "Forensic Investigator", "Police Officer"]}>
                  <EvidenceRegisterPage />
                </ProtectedRoute>
              }
            />
            <Route path="/evidence/:id" element={<ProtectedRoute><EvidenceDetailPage /></ProtectedRoute>} />
            <Route path="/lineage" element={<ProtectedRoute><LineagePage /></ProtectedRoute>} />
            <Route path="/lineage/:id" element={<ProtectedRoute><LineagePage /></ProtectedRoute>} />
            <Route path="/custody" element={<ProtectedRoute><CustodyPage /></ProtectedRoute>} />
            <Route path="/audit" element={<ProtectedRoute><AuditLogsPage /></ProtectedRoute>} />
            <Route path="/verify" element={<ProtectedRoute><IntegrityVerifyPage /></ProtectedRoute>} />
            <Route path="/blockchain" element={<ProtectedRoute><BlockchainPage /></ProtectedRoute>} />
            <Route path="/notifications" element={<ProtectedRoute><NotificationsApprovalsPage /></ProtectedRoute>} />
            <Route
              path="/admin/users"
              element={
                <ProtectedRoute roles={["Administrator"]}>
                  <AdminUsersPage />
                </ProtectedRoute>
              }
            />
            <Route path="/settings" element={<ProtectedRoute><SettingsPage /></ProtectedRoute>} />

            <Route path="*" element={<NotFoundPage />} />
          </Routes>
          </Suspense>
          </BrowserRouter>
        </ThemeProvider>
      </AuthProvider>
    </ErrorBoundary>
  );
}

export default App;
