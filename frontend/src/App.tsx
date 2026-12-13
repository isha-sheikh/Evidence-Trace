import React, { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { LoadingState } from "./components/ui/Primitives";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { trackEvent } from "./lib/analytics";
import { AdminUsersPage } from "./pages/AdminUsersPage";
import { AuditLogsPage } from "./pages/AuditLogsPage";
import { BlockchainPage } from "./pages/BlockchainPage";
import { CasesPage } from "./pages/CasesPage";
import { CustodyPage } from "./pages/CustodyPage";
import { DashboardPage } from "./pages/DashboardPage";
import { EvidenceDetailPage } from "./pages/EvidenceDetailPage";
import { EvidenceRegisterPage } from "./pages/EvidenceRegisterPage";
import { EvidenceVaultPage } from "./pages/EvidenceVaultPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { IntegrityVerifyPage } from "./pages/IntegrityVerifyPage";
import { LandingPage } from "./pages/LandingPage";
import { LineagePage } from "./pages/LineagePage";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { NotificationsApprovalsPage } from "./pages/NotificationsApprovalsPage";
import { PrivacyPage } from "./pages/PrivacyPage";
import { RegisterPage } from "./pages/RegisterPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TermsPage } from "./pages/TermsPage";
import { VerifyEmailPage } from "./pages/VerifyEmailPage";
import { normalizeRole } from "./lib/roles";
import type { UserRole } from "./types";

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
          </BrowserRouter>
        </ThemeProvider>
      </AuthProvider>
    </ErrorBoundary>
  );
}

export default App;
