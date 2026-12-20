import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Check,
  ChevronDown,
  CreditCard,
  Grid2X2,
  ClipboardCheck,
  ScrollText,
  Home,
  LayoutTemplate,
  Link2,
  LogOut,
  Menu,
  Moon,
  MoreHorizontal,
  Plus,
  Search,
  Settings,
  SlidersHorizontal,
  Sun,
  Users,
  Workflow,
} from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import { type Screen } from "@/lib/screens";

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
import { Logo, Button } from "@/components/ui";
import { initials, planLabel, roleLabel } from "@/lib/format";
import { useLogout, useMe, useWorkspace } from "@/lib/session";
import { useLiveWorkspace } from "@/lib/live";
import { useDismiss } from "@/lib/useDismiss";
import { setViewMode, useViewMode } from "@/lib/viewMode";
import { CommandPalette } from "@/components/CommandPalette";
import { NotificationBell } from "@/components/Notifications";
import { useApprovals, useRunCounts, useUsage, useWs } from "@/lib/queries";

export const navItems: Array<[Screen, string, React.ReactNode]> = [
  ["dashboard","Dashboard",<Home />], ["workflows","Workflows",<Workflow />], ["templates","Templates",<LayoutTemplate />],
  ["runs","Runs",<Activity />], ["approvals","Approvals",<ClipboardCheck />], ["connections","Connections",<Link2 />], ["team","Team",<Users />],
  ["audit","Audit log",<ScrollText />],
  ["billing","Usage & plan",<CreditCard />], ["settings","Settings",<Settings />], ["design","Design system",<Grid2X2 />],
];

/** Closes a popover when clicking outside it or pressing Escape. */

function WorkspaceSwitcher() {
  const navigate = useNavigate();
  const { workspace, workspaces, switchTo } = useWorkspace();
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  if (!workspace) return null;
  return (
    <div className="menuAnchor" ref={ref}>
      <button className="workspace" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}>
        <span>{initials(workspace.name)}</span>
        <div>
          <b>{workspace.name}</b>
          <small>{planLabel[workspace.plan]} workspace</small>
        </div>
        <ChevronDown />
      </button>
      {open && (
        <div className="menu" role="menu">
          <small className="menuLabel">Workspaces</small>
          {workspaces.map((w) => (
            <button
              key={w.id}
              role="menuitem"
              onClick={() => {
                switchTo(w.id);
                setOpen(false);
                navigate("/dashboard");
              }}
            >
              <span className="menuAvatar">{initials(w.name)}</span>
              <span className="menuText">
                {w.name}
                <small>{roleLabel[w.role]}</small>
              </span>
              {w.id === workspace.id && <Check />}
            </button>
          ))}
          <hr />
          <button role="menuitem" onClick={() => navigate("/onboarding")}>
            <Plus /> New workspace
          </button>
        </div>
      )}
    </div>
  );
}

/** Shown on every page once a meter passes 80% (research §5: soft warnings, clear behaviour at the limit). */
function UsageBanner() {
  const usage = useUsage();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  if (!usage.data || pathname === "/billing") return null;
  const EFFECT: Record<string, string> = {
    runs: "New live runs are refused until next month.",
    active_workflows: "You can't switch on more workflows.",
    seats: "You can't invite more people.",
    ai_calls: "AI steps will stop until next month.",
  };
  const names: Record<string, string> = { runs: "runs", active_workflows: "active workflows", seats: "team seats", ai_calls: "AI calls" };
  const hot = Object.entries(usage.data.meters).filter(([, m]) => m.state !== "ok");
  if (!hot.length) return null;
  const full = hot.filter(([, m]) => m.state === "full");
  const list = (full.length ? full : hot).map(([k, m]) => `${names[k]} (${m.used.toLocaleString("en-IN")} of ${(m.limit ?? 0).toLocaleString("en-IN")})`).join(", ");
  return (
    <div className={`usageBanner ${full.length ? "full" : ""}`} role="status">
      <AlertTriangle />
      <span>{full.length ? `Limit reached for ${list}. ${full.map(([k]) => EFFECT[k]).join(" ")}` : `Over 80% of this month's ${list}.`}</span>
      <Button variant="ghost" onClick={() => navigate("/billing")}>
        See usage
      </Button>
    </div>
  );
}

function UserMenu() {
  const navigate = useNavigate();
  const { data: me } = useMe();
  const { workspace } = useWorkspace();
  const logout = useLogout();
  const mode = useViewMode();
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  if (!me) return null;
  return (
    <div className="menuAnchor up" ref={ref}>
      <button className="sideUser" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}>
        <span>{initials(me.user.name)}</span>
        <div>
          <b>{me.user.name}</b>
          <small>{workspace ? `Workspace ${roleLabel[workspace.role].toLowerCase()}` : me.user.email}</small>
        </div>
        <MoreHorizontal />
      </button>
      {open && (
        <div className="menu" role="menu">
          <small className="menuLabel">{me.user.email}</small>
          <button role="menuitem" onClick={() => navigate("/settings")}>
            <Settings /> Profile & settings
          </button>
          <button role="menuitem" onClick={() => setViewMode(mode === "simple" ? "advanced" : "simple")} aria-pressed={mode === "advanced"}>
            <SlidersHorizontal /> {mode === "simple" ? "Switch to Advanced view" : "Switch to Simple view"}
          </button>
          <button role="menuitem" onClick={() => logout.mutate()} disabled={logout.isPending}>
            <LogOut /> Log out
          </button>
        </div>
      )}
    </div>
  );
}

export function AppShell({ screen, go, light, toggleTheme, children }: { screen: Screen; go:(s:Screen)=>void; light:boolean; toggleTheme:()=>void; children:React.ReactNode }) {
  const { data: me } = useMe();
  const counts = useRunCounts();
  useLiveWorkspace(useWs().base); // one live stream for the whole app: runs, counts and dashboard stay current
  const attention = counts.data?.needs_attention ?? 0;
  const { isAdmin, canEdit } = useWs();
  const waiting = useApprovals("pending").data?.pending_for_me ?? 0;
  const visible = navItems.filter(([s]) => s !== "design" && (s !== "audit" || isAdmin)); // the audit log is for admins
  const [palette, setPalette] = useState(false);
  const closePalette = useCallback(() => setPalette(false), []);
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem("fp_sidebar") === "collapsed";
    } catch {
      return false;
    }
  });
  const toggleCollapsed = () =>
    setCollapsed((c) => {
      try {
        localStorage.setItem("fp_sidebar", c ? "open" : "collapsed");
      } catch {
        /* private browsing: just don't remember it */
      }
      return !c;
    });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((p) => !p);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return <div className={`appShell${collapsed ? " collapsed" : ""}`}><aside><div className="sideTop"><Logo /><Button variant="ghost" aria-label={collapsed ? "Expand menu" : "Collapse menu"} aria-pressed={collapsed} onClick={toggleCollapsed}><Menu /></Button></div><WorkspaceSwitcher /><nav>{visible.map(([s,n,i])=><button className={screen===s?"active":""} onClick={()=>go(s)} key={s} title={n}>{i}<span>{n}</span>{s==="runs"&&attention>0&&<b className="count" title={`${attention} need attention`}>{attention}</b>}{s==="approvals"&&waiting>0&&<b className="count info" title={`${waiting} waiting for you`}>{waiting}</b>}</button>)}</nav><UserMenu /></aside><div className="appMain"><header className="topbar"><button type="button" className="search" onClick={()=>setPalette(true)} aria-label="Search (Ctrl K)"><Search /><span>Search workflows, runs, people…</span><kbd>{isMac ? "⌘" : "Ctrl"} K</kbd></button>{canEdit&&<Button onClick={()=>go("builder")}><Plus /> Create workflow</Button>}<NotificationBell /><Button variant="ghost" onClick={toggleTheme} aria-label="Toggle theme">{light?<Moon />:<Sun />}</Button><span className="avatar">{me ? initials(me.user.name) : ""}</span></header><main><UsageBanner />{children}</main></div><CommandPalette open={palette} onClose={closePalette} /></div>;
}
