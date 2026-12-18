import { useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { screenPaths, templateDraftPath, type Screen } from "@/lib/screens";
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
import { TemplateStudio } from "@/pages/Templates";
import { Builder } from "@/pages/Builder";
import { Runs } from "@/pages/Runs";
import { RunDetail } from "@/pages/RunDetail";
import { SimplePage } from "@/pages/SimplePage";
import { Team } from "@/pages/Team";
import { Settings } from "@/pages/Settings";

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
  if (isLoading) return <FullPageLoader />;
  if (isError) return <FullPageLoader />; // network down: keep the loader; the query retries.

  if (need === "guest") return me ? <Navigate to={nextPathFor(me)} replace /> : <>{children}</>;
  if (!me) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (need === "unverified") return me.user.email_verified ? <Navigate to={nextPathFor(me)} replace /> : <>{children}</>;
  if (!me.user.email_verified) return <Navigate to="/verify" replace />;
  if (need === "app" && me.workspaces.length === 0) return <Navigate to="/onboarding" replace />;
  return <>{children}</>;
}

export default function App() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { light, toggleTheme } = useTheme();
  const [templateIndex, setTemplateIndex] = useState(0);

  const go = (s: Screen) => {
    // "Use template" from the Templates page opens that template as an editable draft.
    navigate(s === "builder" && pathname === screenPaths.templates ? templateDraftPath : screenPaths[s]);
    window.scrollTo(0, 0);
  };

  const shell = (screen: Screen, content: React.ReactNode) => (
    <Guard need="app">
      <AppShell screen={screen} go={go} light={light} toggleTheme={toggleTheme}>
        {content}
      </AppShell>
    </Guard>
  );
  const simple = (screen: Screen) => shell(screen, <SimplePage screen={screen} go={go} />);

  return (
    <Routes>
      <Route path={screenPaths.landing} element={<Landing go={go} light={light} toggleTheme={toggleTheme} />} />
      <Route path={screenPaths.login} element={<Guard need="guest"><Login /></Guard>} />
      <Route path={screenPaths.signup} element={<Guard need="guest"><Signup /></Guard>} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path={screenPaths.verify} element={<Guard need="unverified"><Verify /></Guard>} />
      <Route path={screenPaths.onboarding} element={<Guard need="verified"><Onboarding /></Guard>} />

      <Route path={screenPaths.dashboard} element={shell("dashboard", <Dashboard go={go} />)} />
      <Route path={screenPaths.workflows} element={simple("workflows")} />
      <Route path={screenPaths.builder} element={shell("builder", <Builder go={go} />)} />
      <Route
        path={screenPaths.templates}
        element={shell("templates", <TemplateStudio key="templates" go={go} draft={false} index={templateIndex} setIndex={setTemplateIndex} />)}
      />
      <Route
        path={templateDraftPath}
        element={shell("templates", <TemplateStudio key="draft" go={go} draft index={templateIndex} setIndex={setTemplateIndex} />)}
      />
      <Route path={screenPaths.runs} element={shell("runs", <Runs go={go} />)} />
      <Route path="/runs/:runId" element={shell("run", <RunDetail go={go} />)} />
      <Route path={screenPaths.connections} element={simple("connections")} />
      <Route path={screenPaths.team} element={shell("team", <Team />)} />
      <Route path={screenPaths.billing} element={simple("billing")} />
      <Route path={screenPaths.settings} element={shell("settings", <Settings />)} />
      <Route path={screenPaths.design} element={simple("design")} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
