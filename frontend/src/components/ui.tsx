import { Webhook } from "lucide-react";
import { siGmail, siGooglesheets, siPaytm, siRazorpay, siShopify, siWhatsapp, siZoho } from "@/components/brandIcons";
import { cx } from "@/lib/cx";

export type BrandName = "WhatsApp" | "Razorpay" | "Paytm" | "Zoho" | "Tally" | "Google Sheets" | "Gmail" | "Slack" | "Shopify";

export const brandIcons = {
  WhatsApp: siWhatsapp,
  Razorpay: siRazorpay,
  Paytm: siPaytm,
  Zoho: siZoho,
  "Google Sheets": siGooglesheets,
  Gmail: siGmail,
  Shopify: siShopify,
} as const;

export function BrandLogo({ name, labelled = false }: { name: BrandName; labelled?: boolean }) {
  if (name === "Slack") {
    return <span className={cx("brandLogo", "slackLogo", labelled && "labelled")} aria-label="Slack"><i /><i /><i /><i /></span>;
  }
  if (name === "Tally") {
    return <span className={cx("brandLogo", "tallyLogo", labelled && "labelled")} aria-label="Tally"><b>T</b></span>;
  }
  const icon = brandIcons[name as keyof typeof brandIcons];
  return <span className={cx("brandLogo", labelled && "labelled")} title={name}><svg viewBox="0 0 24 24" aria-hidden="true"><path d={icon.path} fill={`#${icon.hex}`} /></svg></span>;
}

export function GoogleLogo() {
  return <span className="googleLogo" aria-label="Google"><svg viewBox="0 0 18 18" aria-hidden="true">
    <path fill="#4285F4" d="M17.64 9.205c0-.638-.057-1.252-.164-1.841H9v3.482h4.844a4.14 4.14 0 0 1-1.796 2.716v2.258h2.908C16.658 14.253 17.64 11.946 17.64 9.205Z" />
    <path fill="#34A853" d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.258c-.806.54-1.836.859-3.048.859-2.344 0-4.328-1.585-5.036-3.711H.956v2.333C2.437 15.983 5.482 18 9 18Z" />
    <path fill="#FBBC05" d="M3.964 10.71A5.41 5.41 0 0 1 3.681 9c0-.594.103-1.171.283-1.71V4.957H.956A8.997 8.997 0 0 0 0 9c0 1.452.348 2.827.956 4.043l3.008-2.333Z" />
    <path fill="#EA4335" d="M9 3.58c1.321 0 2.508.454 3.442 1.345l2.582-2.581C13.463.892 11.43 0 9 0 5.482 0 2.437 2.017.956 4.957L3.964 7.29C4.672 5.164 6.656 3.58 9 3.58Z" />
  </svg></span>;
}

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="logo">
      <span className="logoMark"><span /><span /><span /></span>
      {!compact && <strong>FlowPilot</strong>}
    </div>
  );
}

export function Button({
  children,
  variant = "primary",
  className,
  type = "button",
  ...rest
}: Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "className"> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  className?: string;
}) {
  return <button type={type} className={cx("button", variant, className)} {...rest}>{children}</button>;
}

export function Badge({ children, tone = "neutral" }: { children: React.ReactNode; tone?: string }) {
  return <span className={cx("badge", tone)}>{children}</span>;
}

export function IconTile({ children, tone = "tan" }: { children: React.ReactNode; tone?: string }) {
  return <span className={cx("iconTile", tone)}>{children}</span>;
}

export const integrations: BrandName[] = ["WhatsApp", "Razorpay", "Zoho", "Tally", "Google Sheets", "Gmail", "Slack", "Shopify"];

export function MiniWorkflow({ large = false }: { large?: boolean }) {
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

/** Marks screens that still show placeholder numbers until real runs and data exist. */
export function SampleBadge() {
  return (
    <span className="sampleBadge" title="These numbers are placeholders until your workflows run">
      Sample data
    </span>
  );
}
