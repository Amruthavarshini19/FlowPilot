import { Activity, Bell, ChevronDown, CreditCard, Grid2X2, Home, LayoutTemplate, Link2, Menu, Moon, MoreHorizontal, Plus, Search, Settings, Sun, Users, Workflow } from "lucide-react";
import { type Screen } from "@/lib/screens";
import { Logo, Button } from "@/components/ui";

export const navItems: Array<[Screen, string, React.ReactNode]> = [
  ["dashboard","Dashboard",<Home />], ["workflows","Workflows",<Workflow />], ["templates","Templates",<LayoutTemplate />],
  ["runs","Runs",<Activity />], ["connections","Connections",<Link2 />], ["team","Team",<Users />],
  ["billing","Usage & Billing",<CreditCard />], ["settings","Settings",<Settings />], ["design","Design system",<Grid2X2 />],
];

export function AppShell({ screen, go, light, toggleTheme, children }: { screen: Screen; go:(s:Screen)=>void; light:boolean; toggleTheme:()=>void; children:React.ReactNode }) {
  return <div className="appShell"><aside><div className="sideTop"><Logo /><Button variant="ghost"><Menu /></Button></div><button className="workspace"><span>MT</span><div><b>Madras Threads</b><small>Pro workspace</small></div><ChevronDown /></button><nav>{navItems.map(([s,n,i])=><button className={screen===s?"active":""} onClick={()=>go(s)} key={s}>{i}<span>{n}</span>{n==="Runs"&&<b className="count">3</b>}</button>)}</nav><div className="sideUser"><span>PR</span><div><b>Priya Raman</b><small>Workspace admin</small></div><MoreHorizontal /></div></aside><div className="appMain"><header className="topbar"><div className="search"><Search /><input placeholder="Search workflows, runs, people..." /><kbd>⌘ K</kbd></div><Button onClick={()=>go("builder")}><Plus /> Create workflow</Button><Button variant="ghost"><Bell /><i className="unread" /></Button><Button variant="ghost" onClick={toggleTheme}>{light?<Moon />:<Sun />}</Button><span className="avatar">PR</span></header><main>{children}</main></div></div>;
}
