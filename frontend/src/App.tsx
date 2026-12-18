import { useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { screenPaths, templateDraftPath, type Screen } from "@/lib/screens";
import { Landing } from "@/pages/Landing";
import { Auth } from "@/pages/Auth";
import { AppShell } from "@/layout/AppShell";
import { Dashboard } from "@/pages/Dashboard";
import { TemplateStudio } from "@/pages/Templates";
import { Builder } from "@/pages/Builder";
import { Runs } from "@/pages/Runs";
import { RunDetail } from "@/pages/RunDetail";
import { SimplePage } from "@/pages/SimplePage";

const THEME_KEY = "flowpilot.theme";

function useTheme() {
  const [light, setLight] = useState(() => {
    try {
      return localStorage.getItem(THEME_KEY) === "light";
    } catch {
      return false;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(THEME_KEY, light ? "light" : "dark");
    } catch {
      /* storage unavailable: theme just won't persist */
    }
  }, [light]);
  return { light, toggleTheme: () => setLight((v) => !v) };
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

  const theme = light ? "light" : "dark";
  const auth = (screen: Screen) => <Auth screen={screen} go={go} light={light} toggleTheme={toggleTheme} />;
  const shell = (screen: Screen, content: React.ReactNode) => (
    <AppShell screen={screen} go={go} light={light} toggleTheme={toggleTheme}>
      {content}
    </AppShell>
  );
  const simple = (screen: Screen) => shell(screen, <SimplePage screen={screen} go={go} />);

  return (
    <div data-theme={theme}>
      <Routes>
        <Route path={screenPaths.landing} element={<Landing go={go} light={light} toggleTheme={toggleTheme} />} />
        <Route path={screenPaths.login} element={auth("login")} />
        <Route path={screenPaths.signup} element={auth("signup")} />
        <Route path={screenPaths.verify} element={auth("verify")} />
        <Route path={screenPaths.onboarding} element={auth("onboarding")} />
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
        <Route path={screenPaths.team} element={simple("team")} />
        <Route path={screenPaths.billing} element={simple("billing")} />
        <Route path={screenPaths.settings} element={simple("settings")} />
        <Route path={screenPaths.design} element={simple("design")} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </div>
  );
}
