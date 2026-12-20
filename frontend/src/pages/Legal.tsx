import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Logo } from "@/components/ui";

function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="legal">
      <Link to="/" aria-label="FlowPilot home">
        <Logo />
      </Link>
      <p>
        <Link to="/">
          <ArrowLeft size={14} /> Back to FlowPilot
        </Link>
      </p>
      <Badge>Last updated 20 Dec 2026</Badge>
      <h1>{title}</h1>
      <p className="draftNote">
        This is a plain-language draft that describes exactly what FlowPilot does today. It must be reviewed by a lawyer (including for India's Digital
        Personal Data Protection Act) before FlowPilot is offered to paying customers.
      </p>
      {children}
    </div>
  );
}

export function Privacy() {
  return (
    <Shell title="Privacy policy">
      <h2>What we store</h2>
      <ul>
        <li>Your account: name, email address, a securely hashed password (never the password itself), and your Google account id if you sign in with Google.</li>
        <li>Your workspaces: the workflows you build, their versions, team members and roles, and an audit log of changes (who, what, when, IP address).</li>
        <li>
          Runs: the data that started each run (for example a form submission) and what each step received and returned, so you can see, debug and
          replay it. Secrets you saved are hidden as •••• in these records.
        </li>
        <li>Connections: access tokens for apps you connect (Google Sheets, Slack) and secrets you save, encrypted at rest.</li>
      </ul>
      <h2>How long we keep it</h2>
      <p>
        Run history is deleted automatically after 7 days on Starter, 30 days on Pro and 90 days on Business. Accounts, workflows and audit logs are kept
        while the workspace exists.
      </p>
      <h2>Who else sees it</h2>
      <ul>
        <li>
          FlowPilot AI uses Groq to classify, summarise and extract text and to explain failures. Only the text a step needs is sent; stored secrets, card
          numbers, Aadhaar numbers and one-time codes are removed first.
        </li>
        <li>Emails are delivered through our email provider. Apps you connect (Google, Slack) receive only what your workflows send them.</li>
        <li>We don't sell your data or use it for advertising.</li>
      </ul>
      <h2>Your choices</h2>
      <p>
        Admins can remove members, connections and workflows at any time. To get a copy of your data or have your account deleted, contact the team
        running this FlowPilot installation.
      </p>
    </Shell>
  );
}

export function Terms() {
  return (
    <Shell title="Terms of use">
      <h2>The service</h2>
      <p>
        FlowPilot runs the workflows you build: it receives events, runs each step, retries temporary failures and records what happened. You decide what
        your workflows do and are responsible for having the right to send the messages and data they send.
      </p>
      <h2>Plans and limits</h2>
      <p>
        Each plan has monthly limits on runs, active workflows, team members and AI calls, shown on the Usage & plan page. When a limit is reached, new live
        runs are refused with a clear message; nothing already running is stopped. Prices are in Indian rupees and exclude GST. Online payment is not
        live yet.
      </p>
      <h2>Fair use</h2>
      <ul>
        <li>Don't use FlowPilot to send spam, to collect data you aren't allowed to collect, or to attack other systems.</li>
        <li>Webhooks are rate-limited per workflow to keep the service reliable for everyone.</li>
      </ul>
      <h2>AI</h2>
      <p>
        FlowPilot AI can be wrong. Its suggestions are never applied without your click, and low-confidence results are sent for review instead of
        guessed. Put an approval step before anything customer-facing.
      </p>
      <h2>Availability</h2>
      <p>We work to keep FlowPilot running and your data safe, but can't promise it will never be unavailable. Keep your own copies of important data.</p>
    </Shell>
  );
}
