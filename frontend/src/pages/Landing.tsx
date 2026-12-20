import { useEffect } from "react";
import { Activity, ArrowRight, Check, FileText, IndianRupee, Moon, Play, ReceiptIndianRupee, RefreshCcw, Sparkles, Sun, Users, WandSparkles, Workflow, X } from "lucide-react";
import { cx } from "@/lib/cx";
import { type Screen } from "@/lib/screens";
import { useMe } from "@/lib/session";
import { Link } from "react-router-dom";
import { BrandLogo, Logo, Button, Badge, IconTile, integrations, MiniWorkflow } from "@/components/ui";

const LIVE = ["Gmail", "Google Sheets", "Slack"];

export function Landing({ go, light, toggleTheme }: { go: (s: Screen) => void; light: boolean; toggleTheme: () => void }) {
  const { data: me } = useMe();
  const signedIn = !!me?.user.email_verified && me.workspaces.length > 0;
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
          {signedIn ? <Button onClick={() => go("dashboard")}>Open app <ArrowRight /></Button> : <><Button variant="ghost" onClick={() => go("login")}>Log in</Button>
          <Button onClick={() => go("signup")}>Start for free <ArrowRight /></Button></>}
        </div>
      </nav>

      <section className="hero">
        <div className="heroGlow" />
        <div className="heroParticles">{Array.from({ length: 10 }).map((_, i) => <i key={i} />)}</div>
        <div className="eyebrows"><Badge>Made in India</Badge><Badge>IST · ₹ · lakh formats</Badge></div>
        <h1>Automate your work with<br /><em>intelligent workflows</em></h1>
        <p>Build automations by dragging boxes or simply typing what you want. FlowPilot runs them reliably, retries failures, and explains what went wrong.</p>
        <div className="heroActions"><Button onClick={() => go("signup")}>Get started <ArrowRight /></Button><a className="button secondary" href="#features"><Play /> See how it works</a></div>
        <div className="heroPreview">
          <div className="previewBar"><span><i className="dot red" /><i className="dot yellow" /><i className="dot green" /></span><Badge tone="success"><Check /> Every step logged</Badge></div>
          <MiniWorkflow large />
        </div>
      </section>

      <section className="trusted">
        <p>BUILT FOR THE WAY INDIAN TEAMS WORK</p>
        <div className="marqueeTrack">{[0,1].map(group => <div className="marquee" key={group}>{["Shops & sellers", "Finance teams", "Support desks", "HR & recruiters", "Student clubs", "Developers", "Agencies"].map((n) => <span key={`${group}-${n}`}><i>{n[0]}</i>{n}</span>)}</div>)}</div>
      </section>

      <section className="splitSection">
        <div><label>WHY FLOWPILOT</label><h2>Building reliable automation<br /><em>people can trust</em></h2><p>Your business should never depend on a black box. Every run is traceable, every failure is visible, and every fix is within reach.</p><Button onClick={() => go("signup")}>Get started <ArrowRight /></Button></div>
        <div className="stats">{[["Every step", "logged with what it received and returned"], ["3 retries", "with growing waits, never a duplicate message"], ["IST · ₹", "Indian time, dates and lakh formatting by default"]].map(([a,b]) => <div key={a}><strong>{a}</strong><span>{b}</span></div>)}</div>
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
        <div><label>ONE CONNECTED WORKSPACE</label><h2>Connect your favourite<br /><em>tools in minutes</em></h2><p>Secure, guided connections. No fragile scripts or hidden credentials.</p><p className="liveNote"><b>Live today:</b> email (Gmail), Google Sheets, Slack, webhooks and any app with an API. <b>Coming soon:</b> WhatsApp, Razorpay, Zoho, Tally and Shopify.</p><Button variant="secondary" onClick={() => go("connections")}>Explore integrations</Button></div>
        <div className="orbit"><div className="orbitRing r1" /><div className="orbitRing r2" /><div className="orbitCenter"><Logo compact /></div>{integrations.map((n,i) => <span key={n} className={`orbitIcon oi${i}${LIVE.includes(n) ? "" : " soonIcon"}`} title={LIVE.includes(n) ? n : `${n} (coming soon)`}><BrandLogo name={n} /></span>)}</div>
      </section>

      <section id="pricing" className="section pricing">
        <div className="sectionTitle"><label>SIMPLE PRICING</label><h2>Start small. Scale when<br /><em>the value is clear</em></h2><Badge>Free to start · no card needed</Badge></div>
        <div className="priceGrid">{[
          ["Starter", "₹0", ["100 runs / month", "3 active workflows", "300 AI calls · 2 members"]],
          ["Pro", "₹799", ["10,000 runs / month", "Unlimited workflows", "5,000 AI calls · 5 members"]],
          ["Business", "₹2,499", ["1,00,000 runs / month", "Unlimited workflows", "25,000 AI calls · 15 members"]],
        ].map(([name, price, items], i) => <article className={cx("priceCard", i===1 && "popular")} key={name as string}>{i===1 && <Badge tone="success">MOST POPULAR</Badge>}<h3>{name}</h3><div className="price">{price}<small>/month</small></div>{(items as string[]).map(x => <p key={x}><Check />{x}</p>)}<Button variant={i===1 ? "primary" : "secondary"} onClick={() => go("signup")}>Start {name}</Button></article>)}</div>
        <small>Prices exclude GST.</small>
      </section>

      <section className="cta"><Sparkles /><h2>Ready to put your busywork<br />on autopilot?</h2><p>Create your first reliable automation in minutes.</p><Button onClick={() => go("signup")}>Get started for free <ArrowRight /></Button></section>
      <footer><div className="footerBrand"><Logo /><p>Reliable automation for ambitious Indian teams.</p><Badge>Made in India</Badge></div><div className="footerLinks"><a href="#features">Product</a><a href="#pricing">Pricing</a><Link to="/privacy">Privacy</Link><Link to="/terms">Terms</Link></div><small>© 2026 FlowPilot</small></footer>
    </div>
  );
}
