import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bell,
  Bot,
  Check,
  ChevronDown,
  CircleDollarSign,
  Clock3,
  Code2,
  CreditCard,
  Database,
  Eye,
  FileText,
  GitBranch,
  Grid2X2,
  History,
  Home,
  IndianRupee,
  LayoutTemplate,
  Lightbulb,
  Link2,
  ListFilter,
  Mail,
  Menu,
  MessageCircle,
  Moon,
  MoreHorizontal,
  MousePointer2,
  Play,
  Plus,
  ReceiptIndianRupee,
  RefreshCcw,
  Rocket,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Sun,
  Users,
  WandSparkles,
  Webhook,
  Workflow,
  X,
  Zap,
} from "lucide-react";
import {
  siGmail,
  siGooglesheets,
  siPaytm,
  siRazorpay,
  siShopify,
  siWhatsapp,
  siZoho,
} from "simple-icons";

type Screen =
  | "landing"
  | "login"
  | "signup"
  | "verify"
  | "onboarding"
  | "dashboard"
  | "workflows"
  | "templates"
  | "builder"
  | "runs"
  | "run"
  | "connections"
  | "team"
  | "billing"
  | "settings"
  | "design";

const cx = (...classes: Array<string | false | undefined>) => classes.filter(Boolean).join(" ");

type BrandName = "WhatsApp" | "Razorpay" | "Paytm" | "Zoho" | "Tally" | "Google Sheets" | "Gmail" | "Slack" | "Shopify";

const brandIcons = {
  WhatsApp: siWhatsapp,
  Razorpay: siRazorpay,
  Paytm: siPaytm,
  Zoho: siZoho,
  "Google Sheets": siGooglesheets,
  Gmail: siGmail,
  Shopify: siShopify,
} as const;

function BrandLogo({ name, labelled = false }: { name: BrandName; labelled?: boolean }) {
  if (name === "Slack") {
    return <span className={cx("brandLogo", "slackLogo", labelled && "labelled")} aria-label="Slack"><i /><i /><i /><i /></span>;
  }
  if (name === "Tally") {
    return <span className={cx("brandLogo", "tallyLogo", labelled && "labelled")} aria-label="Tally"><b>T</b></span>;
  }
  const icon = brandIcons[name as keyof typeof brandIcons];
  return <span className={cx("brandLogo", labelled && "labelled")} title={name}><svg viewBox="0 0 24 24" aria-hidden="true"><path d={icon.path} fill={`#${icon.hex}`} /></svg></span>;
}

function GoogleLogo() {
  return <span className="googleLogo" aria-label="Google"><svg viewBox="0 0 18 18" aria-hidden="true">
    <path fill="#4285F4" d="M17.64 9.205c0-.638-.057-1.252-.164-1.841H9v3.482h4.844a4.14 4.14 0 0 1-1.796 2.716v2.258h2.908C16.658 14.253 17.64 11.946 17.64 9.205Z" />
    <path fill="#34A853" d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.258c-.806.54-1.836.859-3.048.859-2.344 0-4.328-1.585-5.036-3.711H.956v2.333C2.437 15.983 5.482 18 9 18Z" />
    <path fill="#FBBC05" d="M3.964 10.71A5.41 5.41 0 0 1 3.681 9c0-.594.103-1.171.283-1.71V4.957H.956A8.997 8.997 0 0 0 0 9c0 1.452.348 2.827.956 4.043l3.008-2.333Z" />
    <path fill="#EA4335" d="M9 3.58c1.321 0 2.508.454 3.442 1.345l2.582-2.581C13.463.892 11.43 0 9 0 5.482 0 2.437 2.017.956 4.957L3.964 7.29C4.672 5.164 6.656 3.58 9 3.58Z" />
  </svg></span>;
}

function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="logo">
      <span className="logoMark"><span /><span /><span /></span>
      {!compact && <strong>FlowPilot</strong>}
    </div>
  );
}

function Button({
  children,
  variant = "primary",
  onClick,
  className,
}: {
  children: React.ReactNode;
  variant?: "primary" | "secondary" | "ghost" | "danger";
  onClick?: () => void;
  className?: string;
}) {
  return <button className={cx("button", variant, className)} onClick={onClick}>{children}</button>;
}

function Badge({ children, tone = "neutral" }: { children: React.ReactNode; tone?: string }) {
  return <span className={cx("badge", tone)}>{children}</span>;
}

function IconTile({ children, tone = "tan" }: { children: React.ReactNode; tone?: string }) {
  return <span className={cx("iconTile", tone)}>{children}</span>;
}

const integrations: BrandName[] = ["WhatsApp", "Razorpay", "Zoho", "Tally", "Google Sheets", "Gmail", "Slack", "Shopify"];

function MiniWorkflow({ large = false }: { large?: boolean }) {
  return (
    <div className={cx("miniWorkflow", large && "large")}>
      <div className="gridDots" />
      <div className="flowNode nodeA"><IconTile><Webhook /></IconTile><span><b>Form submitted</b><small>New order form</small></span></div>
      <div className="flowLine lineA"><i /></div>
      <div className="flowNode nodeB"><IconTile tone="green"><BrandLogo name="Google Sheets" /></IconTile><span><b>Add row</b><small>Google Sheets</small></span></div>
      <div className="flowLine lineB"><i /></div>
      <div className="flowNode nodeC"><IconTile tone="amber"><BrandLogo name="WhatsApp" /></IconTile><span><b>Send message</b><small>WhatsApp</small></span></div>
    </div>
  );
}

function Landing({ go, light, toggleTheme }: { go: (s: Screen) => void; light: boolean; toggleTheme: () => void }) {
  useEffect(() => {
    const targets = document.querySelectorAll(
      ".landing .splitSection, .landing .sectionTitle, .landing .featureCard, .landing .useGrid article, .landing .integrationSection > div, .landing .priceCard, .landing .cta",
    );
    targets.forEach((target) => target.classList.add("reveal"));
    const observer = new IntersectionObserver(
      (entries) => entries.forEach((entry) => entry.isIntersecting && entry.target.classList.add("isVisible")),
      { threshold: 0.16, rootMargin: "0px 0px -8% 0px" },
    );
    targets.forEach((target) => observer.observe(target));
    return () => observer.disconnect();
  }, []);

  const features = [
    ["Visual workflow builder", "Connect triggers, actions and logic on a calm, flexible canvas.", <Workflow />],
    ["Build with a sentence", "Describe the outcome. AI turns it into editable, transparent steps.", <WandSparkles />],
    ["Smart retries and queues", "Transient failures retry automatically, without duplicate actions.", <RefreshCcw />],
    ["Live run visibility", "See every input, output and failure explanation as it happens.", <Activity />],
  ];
  return (
    <div className="landing">
      <nav className="nav">
        <Logo />
        <div className="navLinks"><a href="#features">Features</a><a href="#usecases">Use cases</a><a href="#integrations">Integrations</a><a href="#pricing">Pricing</a></div>
        <div className="navActions">
          <Button variant="ghost" onClick={toggleTheme}>{light ? <Moon /> : <Sun />}</Button>
          <Button variant="ghost" onClick={() => go("login")}>Log in</Button>
          <Button onClick={() => go("signup")}>Start for free <ArrowRight /></Button>
        </div>
      </nav>

      <section className="hero">
        <div className="heroGlow" />
        <div className="heroParticles">{Array.from({ length: 10 }).map((_, i) => <i key={i} />)}</div>
        <div className="eyebrows"><Badge>Made in India</Badge><Badge>UPI & GST ready</Badge></div>
        <h1>Automate your work with<br /><em>intelligent workflows</em></h1>
        <p>Build automations by dragging boxes or simply typing what you want. FlowPilot runs them reliably, retries failures, and explains what went wrong.</p>
        <div className="heroActions"><Button onClick={() => go("signup")}>Get started <ArrowRight /></Button><Button variant="secondary" onClick={() => go("builder")}><Play /> View demo</Button></div>
        <div className="heroPreview">
          <div className="previewBar"><span><i className="dot red" /><i className="dot yellow" /><i className="dot green" /></span><Badge tone="success"><Check /> All systems operational</Badge></div>
          <MiniWorkflow large />
        </div>
      </section>

      <section className="trusted">
        <p>TRUSTED BY 2,000+ INDIAN TEAMS</p>
        <div className="marqueeTrack">{[0,1].map(group => <div className="marquee" key={group}>{["Madras Threads", "Spice Route Foods", "Nilgiri Labs", "Bharat Kart", "Tamarind Studio", "Coromandel Pay"].map((n, i) => <span key={`${group}-${n}`}><i>{["M", "S", "N", "B", "T", "C"][i]}</i>{n}</span>)}</div>)}</div>
      </section>

      <section className="splitSection">
        <div><label>WHY FLOWPILOT</label><h2>Building reliable automation<br /><em>people can trust</em></h2><p>Your business should never depend on a black box. Every run is traceable, every failure is visible, and every fix is within reach.</p><Button onClick={() => go("signup")}>Get started <ArrowRight /></Button></div>
        <div className="stats">{[["50,000+", "workflows run daily"], ["99.9%", "runs completed successfully"], ["< 2 sec", "average trigger time"]].map(([a,b]) => <div key={a}><strong>{a}</strong><span>{b}</span></div>)}</div>
      </section>

      <section id="features" className="section">
        <div className="sectionTitle"><label>BUILT FOR CLARITY</label><h2>Everything you need to<br /><em>automate smarter</em></h2></div>
        <div className="bento">{features.map(([title, desc, icon], i) => <article className={cx("featureCard", `f${i}`)} key={title as string}><IconTile>{icon}</IconTile><h3>{title}</h3><p>{desc}</p>{i === 0 && <MiniWorkflow />}{i === 1 && <div className="promptMini"><Sparkles /><span>When a UPI payment arrives, email a GST invoice</span><ArrowRight /></div>}{i === 2 && <div className="queue"><span>Queued</span><span>Running</span><span className="retry">Retrying in 30s</span></div>}{i === 3 && <div className="timelineMini"><span><Check /> Trigger received</span><span className="failed"><X /> Send invoice</span><button>Why did this fail? <Sparkles /></button></div>}</article>)}</div>
      </section>

      <section id="usecases" className="section">
        <div className="sectionTitle"><label>MADE FOR YOUR BUSINESS</label><h2>Built for the way<br /><em>Indian teams work</em></h2></div>
        <div className="useGrid">{[
          ["E-commerce orders", "Confirm orders on WhatsApp and keep stock in sync.", <ReceiptIndianRupee />],
          ["Lead management", "Classify enquiries and route hot leads instantly.", <Users />],
          ["Finance & invoicing", "Turn UPI payments into compliant GST invoices.", <IndianRupee />],
          ["Education & clubs", "Automate registration, reminders and certificates.", <FileText />],
        ].map(([a,b,c]) => <article key={a as string}><IconTile>{c}</IconTile><h3>{a}</h3><p>{b}</p><ArrowRight /></article>)}</div>
      </section>

      <section id="integrations" className="integrationSection">
        <div><label>ONE CONNECTED WORKSPACE</label><h2>Connect your favourite<br /><em>tools in minutes</em></h2><p>Secure, guided connections. No fragile scripts or hidden credentials.</p><Button variant="secondary" onClick={() => go("connections")}>Explore integrations</Button></div>
        <div className="orbit"><div className="orbitRing r1" /><div className="orbitRing r2" /><div className="orbitCenter"><Logo compact /></div>{integrations.map((n,i) => <span key={n} className={`orbitIcon oi${i}`} title={n}><BrandLogo name={n} /></span>)}</div>
      </section>

      <section id="pricing" className="section pricing">
        <div className="sectionTitle"><label>SIMPLE PRICING</label><h2>Start small. Scale when<br /><em>the value is clear</em></h2><Badge>Monthly · Save 20% yearly</Badge></div>
        <div className="priceGrid">{[
          ["Starter", "₹0", ["100 runs / month", "3 workflows", "Basic AI"]],
          ["Pro", "₹799", ["10,000 runs / month", "Unlimited workflows", "AI builder, retries & alerts"]],
          ["Business", "₹2,499", ["1,00,000 runs / month", "Roles & audit logs", "15 team members"]],
        ].map(([name, price, items], i) => <article className={cx("priceCard", i===1 && "popular")} key={name as string}>{i===1 && <Badge tone="success">MOST POPULAR</Badge>}<h3>{name}</h3><div className="price">{price}<small>/month</small></div>{(items as string[]).map(x => <p key={x}><Check />{x}</p>)}<Button variant={i===1 ? "primary" : "secondary"} onClick={() => go("signup")}>Start {name}</Button></article>)}</div>
        <small>Prices exclude GST.</small>
      </section>

      <section className="cta"><Sparkles /><h2>Ready to put your busywork<br />on autopilot?</h2><p>Create your first reliable automation in minutes.</p><Button onClick={() => go("signup")}>Get started for free <ArrowRight /></Button></section>
      <footer><div className="footerBrand"><Logo /><p>Reliable automation for ambitious Indian teams.</p><Badge>Made in India</Badge></div><div className="footerLinks"><span>Product</span><span>Company</span><span>Resources</span><span>Privacy</span></div><small>© 2026 FlowPilot Technologies Pvt. Ltd.</small></footer>
    </div>
  );
}

function Auth({ screen, go, light, toggleTheme }: { screen: Screen; go: (s: Screen) => void; light: boolean; toggleTheme: () => void }) {
  const [step, setStep] = useState(1);
  if (screen === "onboarding") {
    return <div className="onboarding"><header><Logo /><span>Step {step} of 3</span></header><div className="progress"><i style={{ width: `${step * 33.3}%` }} /></div><main className="onboardCard">{step === 1 && <><Badge>WELCOME TO FLOWPILOT</Badge><h2>Create your workspace</h2><p>This is where your team will build and monitor workflows.</p><label>Workspace name</label><input defaultValue="Madras Threads" /><label>Team size</label><select defaultValue="2-10"><option>Just me</option><option>2-10</option><option>11-50</option><option>50+</option></select></>}{step === 2 && <><Badge>YOUR GOALS</Badge><h2>What do you want to automate?</h2><p>Choose all that apply. You can change this later.</p><div className="choiceGrid">{["Order handling","Lead management","Invoices & payments","Event registrations"].map((x,i)=><button className={i<2 ? "selected" : ""} key={x}><IconTile>{i===0?<ReceiptIndianRupee />:i===1?<Users />:<Zap />}</IconTile>{x}<Check /></button>)}</div></>}{step === 3 && <><Badge>FIRST CONNECTION</Badge><h2>Connect the apps you need</h2><p>Choose the tools FlowPilot should use in your first automation. You can add more anytime.</p><div className="choiceGrid">{(["Google Sheets","Gmail","WhatsApp","Razorpay"] as BrandName[]).map((x,i)=><button className={i===0 ? "selected" : ""} key={x}><BrandLogo name={x} labelled />{x}{i===0?<Check />:<Plus />}</button>)}</div></>}<div className="formActions">{step > 1 && <Button variant="ghost" onClick={() => setStep(step-1)}>Back</Button>}<Button onClick={() => step < 3 ? setStep(step+1) : go("dashboard")}>{step === 3 ? "Connect selected & continue" : "Continue"} <ArrowRight /></Button></div></main></div>;
  }
  if (screen === "verify") return <div className="auth"><div className="authBrand"><Logo /><div><h1>One last step.</h1><p>Verify your email to keep your workspace secure.</p></div><MiniWorkflow /></div><div className="authForm"><Button variant="ghost" className="themeToggle" onClick={toggleTheme}>{light?<Moon />:<Sun />}</Button><div className="formCard"><IconTile tone="green"><Mail /></IconTile><h2>Verify your email</h2><p>We sent a 6-digit code to <b>priya@madrasthreads.in</b></p><div className="otp">{[4,8,2,0,1,6].map((n,i)=><input key={i} value={n} readOnly />)}</div><Button className="full" onClick={() => go("onboarding")}>Verify email <ArrowRight /></Button><small>Resend code in 0:24</small></div></div></div>;
  const brandPanel = <div className="authBrand"><Logo /><div><Badge>BUILT FOR RELIABILITY</Badge><h1>Automate the boring work.<br /><em>Keep the control.</em></h1><p>Build once. Know exactly what happened, every time.</p></div><MiniWorkflow /><blockquote>“FlowPilot gives our team confidence that every order is handled.”<footer><b>Priya Raman</b><span>Owner, Madras Threads</span></footer></blockquote></div>;
  if (screen === "login") return <div className="auth">{brandPanel}<div className="authForm"><Button variant="ghost" className="themeToggle" onClick={toggleTheme}>{light?<Moon />:<Sun />}</Button><div className="formCard"><h2>Welcome back</h2><p>Log in to your existing FlowPilot workspace.</p><Button variant="secondary" className="full"><GoogleLogo /> Continue with Google</Button><div className="divider"><span>or continue with email</span></div><label>Work email</label><input type="email" placeholder="priya@company.in" /><div className="passwordLabel"><label>Password</label><button>Forgot password?</button></div><div className="inputIcon"><input type="password" defaultValue="flowpilot123" /><Eye /></div><label className="checkbox"><input type="checkbox" defaultChecked /> Remember me</label><Button className="full" onClick={() => go("dashboard")}>Log in <ArrowRight /></Button><small>New to FlowPilot? <button onClick={() => go("signup")}>Create an account</button></small></div></div></div>;
  return <div className="auth">{brandPanel}<div className="authForm"><Button variant="ghost" className="themeToggle" onClick={toggleTheme}>{light?<Moon />:<Sun />}</Button><div className="formCard"><h2>Create your free account</h2><p>No credit card needed. Start with 100 free runs.</p><Button variant="secondary" className="full"><GoogleLogo /> Continue with Google</Button><div className="divider"><span>or continue with email</span></div><label>Full name</label><input placeholder="Priya Raman" /><label>Work email</label><input placeholder="priya@company.in" /><label>Password</label><div className="inputIcon"><input type="password" defaultValue="flowpilot123" /><Eye /></div><div className="strength"><i /><i /><i /><span>Strong password</span></div><label className="checkbox"><input type="checkbox" defaultChecked /> I agree to the Terms and Privacy Policy</label><Button className="full" onClick={() => go("verify")}>Create account <ArrowRight /></Button><small>Already have an account? <button onClick={() => go("login")}>Log in</button></small></div></div></div>;
}

const navItems: Array<[Screen, string, React.ReactNode]> = [
  ["dashboard","Dashboard",<Home />], ["workflows","Workflows",<Workflow />], ["templates","Templates",<LayoutTemplate />],
  ["runs","Runs",<Activity />], ["connections","Connections",<Link2 />], ["team","Team",<Users />],
  ["billing","Usage & Billing",<CreditCard />], ["settings","Settings",<Settings />], ["design","Design system",<Grid2X2 />],
];

function AppShell({ screen, go, light, toggleTheme, children }: { screen: Screen; go:(s:Screen)=>void; light:boolean; toggleTheme:()=>void; children:React.ReactNode }) {
  return <div className="appShell"><aside><div className="sideTop"><Logo /><Button variant="ghost"><Menu /></Button></div><button className="workspace"><span>MT</span><div><b>Madras Threads</b><small>Pro workspace</small></div><ChevronDown /></button><nav>{navItems.map(([s,n,i])=><button className={screen===s?"active":""} onClick={()=>go(s)} key={s}>{i}<span>{n}</span>{n==="Runs"&&<b className="count">3</b>}</button>)}</nav><div className="sideUser"><span>PR</span><div><b>Priya Raman</b><small>Workspace admin</small></div><MoreHorizontal /></div></aside><div className="appMain"><header className="topbar"><div className="search"><Search /><input placeholder="Search workflows, runs, people..." /><kbd>⌘ K</kbd></div><Button onClick={()=>go("builder")}><Plus /> Create workflow</Button><Button variant="ghost"><Bell /><i className="unread" /></Button><Button variant="ghost" onClick={toggleTheme}>{light?<Moon />:<Sun />}</Button><span className="avatar">PR</span></header><main>{children}</main></div></div>;
}

function Stat({ label, value, change, icon }: { label:string; value:string; change:string; icon:React.ReactNode }) {
  return <article className="statCard"><div><span>{label}</span><IconTile>{icon}</IconTile></div><strong>{value}</strong><small>{change}</small></article>;
}

function Dashboard({ go }: { go:(s:Screen)=>void }) {
  return <><div className="pageHeading"><div><Badge>12 DEC 2026 · 3:45 PM IST</Badge><h1>Good afternoon, Priya</h1><p>Here’s how your automations are performing today.</p></div><Button variant="secondary"><History /> Last 7 days</Button></div><div className="statGrid"><Stat label="Runs this week" value="4,230" change="↑ 12.4% from last week" icon={<Activity />}/><Stat label="Success rate" value="98.7%" change="↑ 0.8% healthier" icon={<ShieldCheck />}/><Stat label="Needs attention" value="3" change="2 new since yesterday" icon={<AlertTriangle />}/><Stat label="Time saved" value="184h" change="About 23 work days" icon={<Clock3 />}/></div><div className="dashboardGrid"><article className="panel chartPanel"><div className="panelHead"><div><h3>Runs over time</h3><p>Last 7 days · all workflows</p></div><Badge tone="success"><span className="pulse" /> Live</Badge></div><div className="chart"><div className="yLabels"><span>1,000</span><span>750</span><span>500</span><span>250</span></div><svg viewBox="0 0 680 190" preserveAspectRatio="none"><defs><linearGradient id="area" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--accent)" stopOpacity=".35"/><stop offset="100%" stopColor="var(--accent)" stopOpacity="0"/></linearGradient></defs><path className="area" d="M0,150 C80,140 90,95 170,110 S250,140 340,70 S450,90 510,45 S620,75 680,25 L680,190 L0,190Z"/><path className="line" d="M0,150 C80,140 90,95 170,110 S250,140 340,70 S450,90 510,45 S620,75 680,25"/></svg><div className="xLabels"><span>06 Dec</span><span>07 Dec</span><span>08 Dec</span><span>09 Dec</span><span>10 Dec</span><span>11 Dec</span><span>12 Dec</span></div></div></article><article className="panel attention"><div className="panelHead"><div><h3>Needs attention</h3><p>Runs that need a decision</p></div><Badge tone="error">3</Badge></div>{[["GST invoice email","Email address rejected","2 min ago"],["Sync Razorpay payouts","Unknown outcome","18 min ago"],["VIP order follow-up","WhatsApp token expired","1 hr ago"]].map(([a,b,c],i)=><button key={a} onClick={()=>go("run")}><span className={i===1?"unknown":"errorDot"}><AlertTriangle /></span><div><b>{a}</b><small>{b} · {c}</small></div><Sparkles /><em>Explain</em></button>)}<Button variant="ghost" onClick={()=>go("runs")}>View all failed runs <ArrowRight /></Button></article></div><article className="panel recent"><div className="panelHead"><div><h3>Recent runs</h3><p>Live activity across your workspace</p></div><Button variant="ghost" onClick={()=>go("runs")}>View all <ArrowRight /></Button></div><table><thead><tr><th>Workflow</th><th>Run ID</th><th>Status</th><th>Duration</th><th>Started</th></tr></thead><tbody>{[["WhatsApp order confirmation","run_9F42K","Success","1.8s","3:43 PM IST"],["GST invoice email","run_9F41Z","Failed","4.2s","3:40 PM IST"],["Lead routing","run_9F40Q","Retrying","12.8s","3:38 PM IST"]].map((r,i)=><tr key={r[1]} onClick={()=>i===1&&go("run")}><td><IconTile>{i===0?<MessageCircle />:i===1?<Mail />:<GitBranch />}</IconTile><b>{r[0]}</b></td><td><code>{r[1]}</code></td><td><Badge tone={i===0?"success":i===1?"error":"warning"}>{r[2]}</Badge></td><td>{r[3]}</td><td>{r[4]}</td></tr>)}</tbody></table><div className="usage"><span>Monthly usage</span><div><i /></div><b>4,230 / 10,000 runs</b></div></article></>;
}

const StepTypes = {
  trigger: { label: "Trigger", color: "#36d695", icon: Play },
  ai: { label: "AI action", color: "#649aff", icon: Sparkles },
  data: { label: "Data action", color: "#a484ff", icon: Database },
  logic: { label: "Condition", color: "#ffbc64", icon: GitBranch },
  message: { label: "Message", color: "#f977ad", icon: MessageCircle },
  log: { label: "Log action", color: "#48cee8", icon: Activity },
};
type StepKind = keyof typeof StepTypes;
type Template = { name: string; category: string; description: string; apps: BrandName[]; steps: [StepKind, string, string][] };
const Templates: Template[] = [
  {name:"High-value order follow-up",category:"E-commerce",description:"Give high-value orders a personal touch, from the first form submission to the final confirmation.",apps:["Google Sheets","WhatsApp","Gmail"],steps:[
    ["trigger","Order form submitted","Capture a new order"],["ai","Summarize the order","Extract key details for the team"],["data","Add row to Google Sheets","Save the order and customer details"],["logic","Order above ₹5,000?","Check whether the order qualifies"],["message","Send WhatsApp offer","Send a discount only to qualifying orders"],["log","Send confirmation email","Confirm the order for every customer"],
  ]},
  {name:"GST invoice delivery",category:"Finance",description:"Turn a completed payment into a GST invoice and send it to your customer.",apps:["Razorpay","Google Sheets","Gmail"],steps:[
    ["trigger","Payment completed","Receive a Razorpay payment"],["data","Look up the order","Find the invoice details in Sheets"],["logic","Validate billing details","Check the email and GST details"],["message","Email the GST invoice","Send the invoice to the customer"],
  ]},
  {name:"Inbound lead routing",category:"Sales",description:"Classify new enquiries and notify the right team with context.",apps:["Google Sheets","Slack"],steps:[
    ["trigger","Enquiry submitted","Capture the contact and message"],["ai","Classify the enquiry","Identify the team best suited to help"],["data","Update the lead sheet","Save the classification and contact"],["message","Notify the team","Post the lead summary to Slack"],
  ]},
];

function TemplateStudio({go, draft, index, setIndex}: {go:(screen:Screen)=>void; draft:boolean; index:number; setIndex:(index:number)=>void}) {
  const template = Templates[index];
  const [step,setStep] = useState(0);
  const [zoom,setZoom] = useState(100);
  const [tested,setTested] = useState(false);
  const [saved,setSaved] = useState(false);
  const [name,setName] = useState(template.name);
  const selected = template.steps[step];
  const frame = "rounded-xl border border-[var(--line)] bg-[var(--surface)]";
  const tile = "grid size-8 shrink-0 place-items-center rounded-lg bg-[var(--node-tint)] text-[var(--node-ink)]";
  return <section className="templateStudio min-w-0 space-y-4">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div><div className="mb-2 flex items-center gap-2 text-sm text-[var(--muted)]"><LayoutTemplate /> Workflow library <span aria-hidden="true">/</span> {draft ? "Draft" : "Templates"}</div><h1 className="text-3xl font-semibold text-[var(--headline)]">{draft ? "Configure workflow" : "Templates"}</h1></div>
      <div className="flex flex-wrap items-center gap-2">
        {draft ? <><Button variant="secondary" onClick={()=>{setTested(true);setSaved(false)}}><Play/> Preview test</Button><Button onClick={()=>setSaved(true)}><Check/> Save draft</Button></> :
        <label className="flex items-center gap-2 text-sm tracking-normal [text-transform:none]"><span className="sr-only">Choose a template</span><select value={index} onChange={e=>{setIndex(Number(e.target.value));setStep(0);setZoom(100)}} className={`${frame} min-h-11 px-3 text-sm text-[var(--cream)]`}>{Templates.map((item,i)=><option key={item.name} value={i}>{item.name}</option>)}</select></label>}
      </div>
    </div>
    <div className="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,1fr)_17rem] xl:grid-cols-[minmax(0,1fr)_19rem]">
      <div className={`${frame} min-w-0 overflow-hidden`}>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--line)] px-4 py-3">
          <div className="flex min-w-0 flex-wrap items-center gap-3">{draft ? <input className="min-w-0 rounded-md border border-[var(--line)] px-2 py-2 text-sm" aria-label="Workflow name" value={name} onChange={event=>{setName(event.target.value);setSaved(false)}}/> : <h2 className="text-lg font-semibold">{template.name}</h2>}<Badge>{draft ? "Draft" : "Preview"}</Badge></div>
          {!draft && <Button onClick={()=>go("builder")}>Use template <ArrowRight/></Button>}
        </div>
        <div className="templateCanvas relative min-h-[29rem] overflow-auto">
          <div className="sticky left-0 top-0 z-10 flex h-0 justify-start p-3">
            <div className={`${frame} flex h-fit flex-col items-center p-1 shadow-lg`} aria-label="Canvas zoom controls">
              <button aria-label="Zoom in" disabled={zoom>=120} onClick={()=>setZoom(zoom+10)} className="grid size-11 place-items-center rounded-md hover:bg-[var(--elevated)] disabled:opacity-50"><Plus/></button>
              <button aria-label="Zoom out" disabled={zoom<=80} onClick={()=>setZoom(zoom-10)} className="size-11 rounded-md text-xl hover:bg-[var(--elevated)] disabled:opacity-50">−</button>
              <button title="Reset zoom" aria-label={`Reset zoom, currently ${zoom}%`} onClick={()=>setZoom(100)} className="size-11 rounded-md text-xs text-[var(--muted)] hover:bg-[var(--elevated)]">{zoom}%</button>
            </div>
          </div>
          <div className="mx-auto flex w-full max-w-md flex-col items-center px-14 py-4" style={{zoom:zoom/100}}>
            {template.steps.map(([kind,title,description],i)=>{
              const type=StepTypes[kind];
              return <div key={title} className="flex w-full flex-col items-center" style={{"--node":type.color} as React.CSSProperties}>
                {i>0&&<span aria-hidden="true" className="templateEdge relative h-5 w-px bg-[var(--node)]"/>}
                <button onClick={()=>setStep(i)} aria-pressed={step===i} className="templateNode flex min-h-14 w-full max-w-72 items-center gap-3 rounded-lg border px-3 py-2 text-left transition-colors">
                  <span className={tile}><type.icon/></span><span className="min-w-0 flex-1"><strong className="block text-sm leading-tight">{title}</strong><span className="mt-0.5 block text-sm leading-tight text-[var(--muted)]">{description}</span></span><MoreHorizontal className="shrink-0 text-[var(--muted)]"/>
                </button>
              </div>;
            })}
          </div>
          <div className="absolute bottom-3 right-3 hidden w-20 rounded-md border border-[var(--line)] bg-[var(--surface)] p-2 sm:block" aria-hidden="true">
            {template.steps.map(([kind,title])=><span key={title} className="mx-auto my-1 block h-1 w-8 rounded-full" style={{background:StepTypes[kind].color}}/>)}
          </div>
        </div>
      </div>
      <aside className={`${frame} divide-y divide-[var(--line)]`}>
        <div className="space-y-3 p-4"><div className="flex items-center justify-between gap-2"><h2 className="text-lg font-semibold">Workflow overview</h2><Badge>{template.category}</Badge></div><p className="text-sm">{template.description}</p><div className="grid grid-cols-2 gap-2">{[[template.steps.length,"Steps"],[template.apps.length,"Apps"]].map(([value,label])=><div key={label} className={`${frame} px-3 py-2`}><b className="block text-xl text-[var(--headline)]">{value}</b><span className="text-sm text-[var(--muted)]">{label}</span></div>)}</div></div>
        <div className="space-y-3 p-4"><h3 className="text-base font-semibold">Selected step</h3><div className="flex items-center gap-2" style={{"--node":StepTypes[selected[0]].color} as React.CSSProperties}><span className={`${tile} templateNode`}><Zap/></span><div><b className="block text-sm">{selected[1]}</b><span className="text-sm text-[var(--muted)]">{StepTypes[selected[0]].label}</span></div></div><p className="text-sm">{selected[2]}.</p></div>
        <div className="space-y-3 p-4"><h3 className="text-base font-semibold">Connected apps</h3><div className="flex flex-wrap gap-2">{template.apps.map(app=><span key={app} className="flex items-center gap-2 text-sm"><BrandLogo name={app} labelled/>{app}</span>)}</div></div>
        {draft && (tested || saved) && <p role="status" className="p-4 text-sm">{saved ? "Draft saved for this preview session." : `Preview passed: ${template.steps.length} steps checked. No external apps were contacted.`}</p>}
      </aside>
    </div>
    <div className="grid gap-3 sm:grid-cols-3">
      {Templates.map((item,i)=><button key={item.name} aria-pressed={index===i} onClick={()=>{setIndex(i);setStep(0);setZoom(100);setName(item.name);setSaved(false);setTested(false)}} className={`${frame} min-h-24 p-4 text-left transition-colors hover:border-[var(--accent)] aria-pressed:border-[var(--accent)]`}><span className="mb-2 flex items-center gap-2 text-sm text-[var(--accent)]"><LayoutTemplate/>{item.category}</span><strong className="text-sm">{item.name}</strong><span className="mt-1 block text-sm text-[var(--muted)]">{item.steps.length} steps · {item.apps.length} apps</span></button>)}
    </div>
  </section>;
}

function WorkflowNode({ className, icon, title, sub, status="success" }: { className:string; icon:React.ReactNode; title:string; sub:string; status?:string }) {
  return <div className={cx("canvasNode",className,status)}><span className="handle left" /><IconTile>{icon}</IconTile><div><b>{title}</b><small>{sub}</small></div><span className="nodeStatus" /><span className="handle right" /></div>;
}

function Builder({ go }: { go:(s:Screen)=>void }) {
  const [testing,setTesting]=useState(false); const [published,setPublished]=useState(false);
  return <div className="builder"><div className="builderTop"><div><Button variant="ghost" onClick={()=>go("workflows")}><ArrowRight className="back" /></Button><div><b>High-value order follow-up</b><span>v7 · <i /> Saved</span></div></div><div><Button variant="secondary" onClick={()=>setTesting(true)}><Play /> {testing?"Testing…":"Test run"}</Button><Button onClick={()=>setPublished(true)}><Rocket /> Publish</Button><Button variant="ghost"><MoreHorizontal /></Button></div></div><div className="builderBody"><aside className="nodePanel"><h3>Nodes</h3><div className="search small"><Search /><input placeholder="Search nodes..." /></div>{[["TRIGGERS",[["Webhook",<Webhook />],["Schedule",<Clock3 />],["Form submitted",<FileText />]]],["ACTIONS",[["Send email",<BrandLogo name="Gmail" />],["WhatsApp message",<BrandLogo name="WhatsApp" />],["Add row to Sheet",<BrandLogo name="Google Sheets" />]]],["LOGIC & AI",[["Condition",<GitBranch />],["AI classify",<Bot />],["HTTP request",<Code2 />]]]].map(([cat,items])=><div className="nodeGroup" key={cat as string}><label>{cat}</label>{(items as Array<[string,React.ReactNode]>).map(([n,i])=><button key={n}><IconTile>{i}</IconTile>{n}<Plus /></button>)}</div>)}</aside><section className="canvas"><div className="gridDots" /><svg className="connections"><path d="M210 210 C270 210 260 320 330 320"/><path d="M520 320 C580 320 575 210 640 210"/><path d="M830 210 C900 210 890 120 950 120"/><path d="M830 210 C900 210 890 310 950 310"/></svg><WorkflowNode className="cn1" icon={<FileText />} title="Form submitted" sub="New order form"/><WorkflowNode className="cn2" icon={<BrandLogo name="Google Sheets" />} title="Add row" sub="Orders · Google Sheets"/><WorkflowNode className="cn3" icon={<GitBranch />} title="Order above ₹5,000?" sub="Condition · amount"/><span className="edgeLabel yes">Yes</span><span className="edgeLabel no">No</span><WorkflowNode className="cn4" icon={<BrandLogo name="WhatsApp" />} title="Send discount code" sub="WhatsApp Business" status={testing?"running":"success"}/><WorkflowNode className="cn5" icon={<BrandLogo name="Gmail" />} title="Send confirmation" sub="Gmail" /><div className="aiBar"><Sparkles /><input placeholder="Describe what you want to build..." /><Button>Generate</Button></div><div className="canvasTools"><Button variant="ghost">−</Button><span>82%</span><Button variant="ghost">+</Button><Button variant="ghost"><MousePointer2 /></Button></div><div className="minimap"><span /><span /><span /><span /></div></section><aside className="settingsPanel"><div className="panelHead"><div><h3>Send discount code</h3><p>WhatsApp Business</p></div><Button variant="ghost"><X /></Button></div><div className="tabs"><button className="active">Configure</button><button>Test</button><button>Logs</button></div><label>Connection</label><select><option>Madras Threads WhatsApp</option></select><label>Recipient</label><div className="tokenInput"><span>{"{{ form.phone }}"}</span></div><label>Message</label><textarea defaultValue={"Hi {{form.name}}, use PILOT10 for 10% off your order. Thank you!"}/><label>Retry policy</label><div className="fieldRow"><select><option>3 retries</option></select><select><option>30 seconds</option></select></div><div className="hint"><ShieldCheck />Retries use exponential backoff and never repeat confirmed messages.</div></aside></div>{testing&&<div className="toast success"><Check /><div><b>Test run passed</b><span>5 steps completed in 2.8 seconds</span></div><button onClick={()=>setTesting(false)}><X /></button></div>}{published&&<div className="modalWrap"><div className="modal"><IconTile tone="green"><Rocket /></IconTile><h2>Publish this workflow?</h2><p>Version 7 will go live immediately. New form submissions will trigger this workflow.</p><div><Button variant="secondary" onClick={()=>setPublished(false)}>Cancel</Button><Button onClick={()=>go("runs")}>Publish workflow <ArrowRight /></Button></div></div></div>}</div>;
}

function Runs({ go }: { go:(s:Screen)=>void }) {
  return <><div className="pageHeading"><div><Badge tone="success"><span className="pulse"/> LIVE</Badge><h1>Runs</h1><p>Every workflow execution, with complete step-by-step visibility.</p></div><Button variant="secondary"><RefreshCcw /> Retry selected</Button></div><div className="filterBar"><div className="search"><Search/><input placeholder="Search by run ID or workflow..."/></div><Button variant="secondary"><ListFilter/> Status: All</Button><Button variant="secondary"><Clock3/> 06–12 Dec 2026 · IST</Button></div><article className="panel runTable"><div className="tabs"><button className="active">All</button><button>Failed <b>8</b></button><button>Needs attention <b>3</b></button></div><table><thead><tr><th><input type="checkbox"/></th><th>Run ID</th><th>Workflow</th><th>Status</th><th>Duration</th><th>Started at</th><th/></tr></thead><tbody>{Array.from({length:7}).map((_,i)=><tr key={i} onClick={()=>i===1&&go("run")}><td><input type="checkbox"/></td><td><code>run_9F4{2-i}{["K","Z","Q","H","A","V","M"][i]}</code></td><td><b>{["WhatsApp order confirmation","GST invoice email","Lead routing","Razorpay payout sync","New student registration","Order sheet sync","Review request"][i]}</b></td><td><Badge tone={i===1?"error":i===2?"warning":i===3?"unknown":"success"}>{i===1?"Failed":i===2?"Retrying":i===3?"Unknown outcome":"Success"}</Badge></td><td>{(1.8+i*.7).toFixed(1)}s</td><td>12 Dec 2026, 3:{43-i*3} PM IST</td><td><MoreHorizontal/></td></tr>)}</tbody></table></article></>;
}

function RunDetail({ go }: { go:(s:Screen)=>void }) {
  const [fixed,setFixed]=useState(false);
  return <><div className="runHeader"><Button variant="ghost" onClick={()=>go("runs")}><ArrowRight className="back"/> Runs</Button><div><h1>GST invoice email</h1><code>run_9F41Z</code></div><Badge tone={fixed?"success":"error"}>{fixed?<><Check/> Success</>:<><X/> Failed</>}</Badge><span>4.2s · 12 Dec 2026, 3:40 PM IST</span><Button variant="secondary" onClick={()=>setFixed(true)}><RefreshCcw/> Retry run</Button></div><div className="runDetail"><section className="runTimeline"><div className="liveLine"><Badge tone="success"><span className="pulse"/> Live updates</Badge><span>All events shown in IST</span></div>{[["Razorpay payment received","Trigger","320ms"],["Fetch order details","HTTP request","840ms"],["Create GST invoice","Document","1.2s"],["Send invoice email","Gmail","1.8s"]].map(([a,b,c],i)=><div className={cx("step",i===3&&!fixed&&"failed")} key={a}><span className="stepDot">{i===3&&!fixed?<X/>:<Check/>}</span><div><b>{a}</b><span>{b}</span></div><small>{c}</small>{i===3&&!fixed&&<div className="stepError"><code>EMAIL_ADDRESS_REJECTED</code><p>Recipient address “kavya@nilgirilabs,com” is invalid.</p></div>}</div>)}</section><section className="runInspector">{!fixed?<div className="aiExplain"><div><IconTile><Sparkles/></IconTile><span><b>Why did this fail?</b><small>Plain-language explanation from FlowPilot AI</small></span></div><h3>The customer’s email address contains a typo.</h3><p>The address uses a comma before “com”, so Gmail rejected it before sending. No email was delivered and it is safe to retry.</p><div className="suggestion"><Lightbulb/><div><b>Suggested fix</b><span>Replace <code>nilgirilabs,com</code> with <code>nilgirilabs.com</code></span></div></div><div><Button variant="secondary">View source data</Button><Button onClick={()=>setFixed(true)}><WandSparkles/> Apply fix & retry</Button></div></div>:<div className="successState"><IconTile tone="green"><Check/></IconTile><h2>Run completed successfully</h2><p>The email address was corrected and the GST invoice was delivered at 3:46 PM IST.</p><Button onClick={()=>go("dashboard")}>Back to dashboard</Button></div>}<article className="panel logPanel"><div className="tabs"><button className="active">Input</button><button>Output</button><button>Logs</button></div><pre>{`{
  "customer": "Kavya Nair",
  "invoice": "INV-2026-1842",
  "amount": "₹8,450.00",
  "gst": "18%",
  "email": "kavya@nilgirilabs${fixed?".":","}com"
}`}</pre></article></section></div></>;
}

function SimplePage({ screen, go }: { screen:Screen; go:(s:Screen)=>void }) {
  if(screen==="connections") return <><div className="pageHeading"><div><h1>Connections</h1><p>Securely connect the real-world apps your workflows rely on.</p></div><Button><Plus/> New connection</Button></div><div className="integrationGrid">{([...integrations,"Paytm"] as BrandName[]).map((n,i)=><article className="panel" key={n}><BrandLogo name={n} labelled /><div><h3>{n}</h3><p>{i===2?"Credentials expire in 3 days":i<5?"Connected as Madras Threads":"Not connected"}</p></div><Badge tone={i===2?"warning":i<5?"success":"neutral"}>{i===2?"Reconnect":i<5?"Connected":"Connect"}</Badge></article>)}</div></>;
  if(screen==="team") return <><div className="pageHeading"><div><h1>Team</h1><p>Manage access to the Madras Threads workspace.</p></div><Button><Plus/> Invite member</Button></div><article className="panel recent"><table><thead><tr><th>Member</th><th>Role</th><th>Last active</th><th>Status</th><th/></tr></thead><tbody>{[["Priya Raman","priya@madrasthreads.in","Admin"],["Arjun Mehta","arjun@madrasthreads.in","Editor"],["Sneha Reddy","sneha@madrasthreads.in","Viewer"],["Imran Khan","imran@madrasthreads.in","Editor"]].map((r,i)=><tr key={r[0]}><td><span className="avatar">{r[0].split(" ").map(x=>x[0]).join("")}</span><div><b>{r[0]}</b><small>{r[1]}</small></div></td><td><Badge>{r[2]}</Badge></td><td>{i===0?"Now":`${i*2} hours ago`}</td><td><Badge tone="success">Active</Badge></td><td><MoreHorizontal/></td></tr>)}</tbody></table></article></>;
  if(screen==="billing") return <><div className="pageHeading"><div><h1>Usage & billing</h1><p>Plan, usage, payments and GST invoices.</p></div><Button><Rocket/> Upgrade plan</Button></div><div className="billingGrid"><article className="panel planCard"><Badge>PRO PLAN</Badge><h2>₹799 <small>/ month</small></h2><p>Renews 12 Jan 2027 · GST charged separately</p><div className="usageRows"><span><b>4,230</b> / 10,000 runs</span><div><i style={{width:"42.3%"}}/></div><span><b>8</b> / Unlimited workflows</span><div><i style={{width:"18%"}}/></div><span><b>2</b> / 3 team seats</span><div><i style={{width:"66%"}}/></div></div></article><article className="panel payment"><h3>Payment methods</h3><div><IconTile><CreditCard/></IconTile><span><b>Visa ending 4417</b><small>Primary · Expires 08/29</small></span><Badge>Primary</Badge></div><div><IconTile><IndianRupee/></IconTile><span><b>priya@upi</b><small>Verified UPI ID</small></span></div></article></div><article className="panel recent"><div className="panelHead"><div><h3>Invoices</h3><p>All amounts include GST 18%</p></div></div><table><thead><tr><th>Invoice</th><th>Date</th><th>Subtotal</th><th>GST 18%</th><th>Total</th><th/></tr></thead><tbody>{["Dec","Nov","Oct"].map((m,i)=><tr key={m}><td><b>INV-2026-{1284-i}</b></td><td>12 {m} 2026</td><td>₹799.00</td><td>₹143.82</td><td><b>₹942.82</b></td><td><Button variant="ghost"><FileText/> PDF</Button></td></tr>)}</tbody></table></article></>;
  if(screen==="design") return <><div className="pageHeading"><div><Badge>FOUNDATIONS · COMPONENTS · MOTION</Badge><h1>FlowPilot design system</h1><p>A vivid plum, pink and coral system for reliable automation.</p></div></div><div className="designGrid"><article className="panel"><h3>Core colour palette</h3><div className="swatches">{["ink","plum","berry","pink","blush","coral"].map(x=><span className={x} key={x}><i/>{x}</span>)}</div></article><article className="panel typeSpec"><h3>Typography</h3><h1>Display / Space Grotesk</h1><h2>Heading two / 36</h2><p>Body and interface text uses Inter for maximum clarity.</p><code>run_9F41Z · JetBrains Mono</code></article><article className="panel"><h3>Components</h3><div className="componentRow"><Button>Primary action</Button><Button variant="secondary">Secondary</Button><Badge tone="success">Success</Badge><Badge tone="error">Failed</Badge><span className="avatar">PR</span></div><input placeholder="Input field with focus state"/><div className="progressDemo"><i/></div></article><article className="panel"><h3>Motion principles</h3><ul><li>Interaction fade · 150–250ms</li><li>Entrance slide-up · 16px</li><li>Running pulse · 1.5s</li><li>OTP error shake · 300ms</li></ul></article></div></>;
  return <><div className="pageHeading"><div><h1>{screen==="settings"?"Settings":"Workflows"}</h1><p>{screen==="settings"?"Manage your profile, workspace, notifications and security.":"Build, activate and monitor every workflow."}</p></div>{screen==="workflows"&&<Button onClick={()=>go("builder")}><Plus/> Create workflow</Button>}</div>{screen==="settings"?<div className="settingsLayout"><div className="settingsTabs">{["Profile","Workspace","API keys & secrets","Notifications","Security","Danger zone"].map((n,i)=><button className={i===0?"active":""}>{n}</button>)}</div><article className="panel settingsForm"><h2>Profile</h2><p>Your personal details and local preferences.</p><label>Full name</label><input defaultValue="Priya Raman"/><label>Email</label><input defaultValue="priya@madrasthreads.in"/><label>Phone</label><input defaultValue="+91 98765 43210"/><label>Timezone</label><select><option>India Standard Time (IST) · UTC+5:30</option></select><Button>Save changes</Button></article></div>:<div className="workflowGrid">{["WhatsApp order confirmation","GST invoice email","Lead routing","Razorpay payout sync","VIP order follow-up"].map((n,i)=><article className="panel workflowCard" key={n} onClick={()=>go("builder")}><div><IconTile>{i%2?<Mail/>:<Workflow/>}</IconTile><Badge tone={i===4?"neutral":"success"}>{i===4?"Draft":"Active"}</Badge></div><h3>{n}</h3><p>Last run 12 Dec 2026, 3:{43-i*4} PM IST</p><div><span>{99-i*.6}% success</span><b>{238+i*84} runs</b></div></article>)}</div>}</>;
}

export default function App() {
  const [screen,setScreen]=useState<Screen>("landing");
  const [light,setLight]=useState(false);
  const [templateIndex,setTemplateIndex]=useState(0);
  const [templateDraft,setTemplateDraft]=useState(false);
  const go=(s:Screen)=>{setTemplateDraft(s==="builder" && screen==="templates");setScreen(s);window.scrollTo(0,0)};
  if(screen==="landing") return <div data-theme={light?"light":"dark"}><Landing go={go} light={light} toggleTheme={()=>setLight(!light)}/></div>;
  if(["login","signup","verify","onboarding"].includes(screen)) return <div data-theme={light?"light":"dark"}><Auth screen={screen} go={go} light={light} toggleTheme={()=>setLight(!light)}/></div>;
  const content=screen==="templates" || (screen==="builder" && templateDraft)?<TemplateStudio key={screen} go={go} draft={templateDraft} index={templateIndex} setIndex={setTemplateIndex}/>:screen==="dashboard"?<Dashboard go={go}/>:screen==="builder"?<Builder go={go}/>:screen==="runs"?<Runs go={go}/>:screen==="run"?<RunDetail go={go}/>:<SimplePage screen={screen} go={go}/>;
  return <div data-theme={light?"light":"dark"}><AppShell screen={templateDraft?"templates":screen} go={go} light={light} toggleTheme={()=>setLight(!light)}>{content}</AppShell></div>;
}
