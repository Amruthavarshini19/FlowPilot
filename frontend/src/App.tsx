import { Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { screenPaths, type Screen } from "@/lib/screens";
import { useMe } from "@/lib/session";
import { useTheme } from "@/lib/theme";
import { Logo } from "@/components/ui";
import { Landing } from "@/pages/Landing";
import { Login } from "@/pages/auth/Login";
import { Signup } from "@/pages/auth/Signup";
import { Verify } from "@/pages/auth/Verify";
import { Onboarding } from "@/pages/auth/Onboarding";
import { ForgotPassword, ResetPassword } from "@/pages/auth/PasswordReset";
import { nextPathFor } from "@/pages/auth/routing";
import { AppShell } from "@/layout/AppShell";
import { Dashboard } from "@/pages/Dashboard";
import { Templates } from "@/pages/Templates";
import { Workflows } from "@/pages/Workflows";
import { WorkflowEditor } from "@/pages/WorkflowEditor";
import { Runs } from "@/pages/Runs";
import { RunDetail } from "@/pages/RunDetail";
import { Connections } from "@/pages/Connections";
import { Billing } from "@/pages/Billing";
import { Privacy, Terms } from "@/pages/Legal";
import { GoogleDone } from "@/pages/auth/GoogleButton";
import { Team } from "@/pages/Team";
import { Settings } from "@/pages/Settings";
import { Approvals } from "@/pages/Approvals";
import { ApprovePage } from "@/pages/ApprovePage";
import { AuditLog } from "@/pages/AuditLog";
import { InviteAccept } from "@/pages/InviteAccept";
import { useLocation } from "react-router-dom";

function FullPageLoader() {
  return (
    <div className="fullPageLoader" role="status" aria-label="Loading">
      <Logo />
    </div>
  );
}

type Gate = "guest" | "unverified" | "verified" | "app";

/**
 * Sends people to the screen that matches their account state:
 * guest → login/signup, unverified → /verify, no workspace → /onboarding, otherwise the app.
 */
function Guard({ need, children }: { need: Gate; children: React.ReactNode }) {
  const { data: me, isLoading, isError } = useMe();
  const location = useLocation();
  if (isLoading || isError) return <FullPageLoader />; // on a network error the query retries

  if (need === "guest") return me ? <Navigate to={nextPathFor(me)} replace /> : <>{children}</>;
  if (!me) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (need === "unverified") return me.user.email_verified ? <Navigate to={nextPathFor(me)} replace /> : <>{children}</>;
  if (!me.user.email_verified) return <Navigate to="/verify" replace />;
  if (need === "app" && me.workspaces.length === 0) return <Navigate to={nextPathFor(me)} replace />;
  return <>{children}</>;
}

export default function App() {
  const navigate = useNavigate();
  const { light, toggleTheme } = useTheme();

  const go = (s: Screen) => {
    navigate(screenPaths[s]);
    window.scrollTo(0, 0);
  };

  const shell = (screen: Screen, content: React.ReactNode) => (
    <Guard need="app">
      <AppShell screen={screen} go={go} light={light} toggleTheme={toggleTheme}>
        {content}
      </AppShell>
    </Guard>
  );

  return (
    <Routes>
      <Route path={screenPaths.landing} element={<Landing go={go} light={light} toggleTheme={toggleTheme} />} />
      <Route path={screenPaths.login} element={<Guard need="guest"><Login /></Guard>} />
      <Route path={screenPaths.signup} element={<Guard need="guest"><Signup /></Guard>} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/auth/done" element={<GoogleDone />} />
      <Route path="/privacy" element={<Privacy />} />
      <Route path="/terms" element={<Terms />} />
      <Route path={screenPaths.verify} element={<Guard need="unverified"><Verify /></Guard>} />
      <Route path={screenPaths.onboarding} element={<Guard need="verified"><Onboarding /></Guard>} />

      <Route path="/dashboard" element={shell("dashboard", <Dashboard />)} />
      <Route path="/workflows" element={shell("workflows", <Workflows />)} />
      <Route path="/workflows/:workflowId" element={shell("workflows", <WorkflowEditor />)} />
      <Route path="/templates" element={shell("templates", <Templates />)} />
      <Route path="/runs" element={shell("runs", <Runs />)} />
      <Route path="/runs/:runId" element={shell("runs", <RunDetail />)} />
      <Route path="/connections" element={shell("connections", <Connections />)} />
      <Route path="/team" element={shell("team", <Team />)} />
      <Route path="/approvals" element={shell("approvals", <Approvals />)} />
      <Route path="/audit" element={shell("audit", <AuditLog />)} />
      {/* Public pages behind links in emails: they work with or without a login. */}
      <Route path="/invite/:token" element={<InviteAccept />} />
      <Route path="/approve/:token" element={<ApprovePage />} />
      <Route path="/billing" element={shell("billing", <Billing />)} />
      <Route path="/settings" element={shell("settings", <Settings />)} />
      <Route path="/design" element={<Navigate to="/dashboard" replace />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
