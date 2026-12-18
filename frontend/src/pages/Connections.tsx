import { useEffect, useState } from "react";
import { Check, RefreshCcw, ShieldCheck, Trash2 } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Badge, BrandLogo, Button, type BrandName } from "@/components/ui";
import { FormError } from "@/components/forms";
import { ago } from "@/components/run";
import { api, type ConnectionInfo } from "@/lib/api";
import { useConnections, useWs } from "@/lib/queries";

const LATER: BrandName[] = ["WhatsApp", "Razorpay", "Slack", "Zoho", "Tally", "Shopify", "Paytm"];

export function Connections() {
  const qc = useQueryClient();
  const { base, canEdit } = useWs();
  const conns = useConnections();
  const [params, setParams] = useSearchParams();
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (params.get("connected")) setNotice({ ok: true, text: `Connected ${params.get("account") ?? "your Google account"}.` });
    else if (params.get("error")) setNotice({ ok: false, text: params.get("error")! });
    if (params.get("connected") || params.get("error")) setParams({}, { replace: true });
  }, [params, setParams]);

  const connect = useMutation({
    mutationFn: () => api<{ url: string }>(`${base}/connections/google/start`, { method: "POST", body: { return_to: "/connections" } }),
    onSuccess: ({ url }) => window.location.assign(url),
  });
  const check = useMutation({
    mutationFn: (id: string) => api<ConnectionInfo>(`${base}/connections/${id}/check`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["connections"] }),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api<void>(`${base}/connections/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["connections"] }),
  });

  const google = conns.data?.providers.google;
  const items = conns.data?.items ?? [];

  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Connections</h1>
          <p>Accounts your workflows use. Logins are stored encrypted and checked every few hours, so an expired one is flagged before it breaks a run.</p>
        </div>
        {canEdit && google?.configured && (
          <Button onClick={() => connect.mutate()} disabled={connect.isPending}>
            <BrandLogo name="Google Sheets" /> {connect.isPending ? "Opening Google…" : "Connect Google"}
          </Button>
        )}
      </div>
      {notice && <p className={notice.ok ? "noticeOk" : "formError"} role="status">{notice.ok && <Check />} {notice.text}</p>}
      <FormError error={connect.error ?? check.error ?? remove.error} />

      {google && !google.configured && (
        <div className="hint warn setupBox">
          <b>Google isn't set up on this server yet.</b> Add <code>GOOGLE_CLIENT_ID</code> and <code>GOOGLE_CLIENT_SECRET</code> to <code>.env</code>, then restart FlowPilot. The OAuth client's
          redirect URI must be <code>{google.redirect_uri}</code>.
        </div>
      )}

      <div className="integrationGrid">
        {items.map((c) => (
          <article className="panel connectionCard" key={c.id}>
            <BrandLogo name="Google Sheets" labelled />
            <div>
              <h3>Google · {c.account}</h3>
              <p>
                {c.status === "healthy" ? `Checked ${ago(c.last_checked_at)}` : c.last_error}
                {c.last_used_at ? ` · last used ${ago(c.last_used_at)}` : ""}
              </p>
            </div>
            <Badge tone={c.status === "healthy" ? "success" : "error"}>{c.status === "healthy" ? "Connected" : "Reconnect needed"}</Badge>
            {canEdit && (
              <div className="cardActions">
                {c.status === "broken" ? (
                  <Button onClick={() => connect.mutate()}>
                    <RefreshCcw /> Reconnect
                  </Button>
                ) : (
                  <Button variant="ghost" onClick={() => check.mutate(c.id)} disabled={check.isPending}>
                    <ShieldCheck /> Check now
                  </Button>
                )}
                <Button variant="ghost" aria-label={`Remove ${c.account}`}
                  onClick={() => window.confirm(`Remove ${c.account}? Workflows using it will stop until you connect again.`) && remove.mutate(c.id)}>
                  <Trash2 />
                </Button> {/* prettier-ignore */}
              </div>
            )}
          </article>
        ))}
        {items.length === 0 && google?.configured && (
          <article className="panel connectionCard">
            <BrandLogo name="Google Sheets" labelled />
            <div>
              <h3>Google Sheets</h3>
              <p>Add, update and find rows in your spreadsheets.</p>
            </div>
            <Badge>Not connected</Badge>
          </article>
        )}
      </div>

      <h2 className="sectionLabel">Coming with Phase 4</h2>
      <div className="integrationGrid muted">
        {LATER.map((n) => (
          <article className="panel" key={n}>
            <BrandLogo name={n} labelled />
            <div>
              <h3>{n}</h3>
              <p>Not available yet. Until then, use the HTTP request block with the app's API.</p>
            </div>
            <span className="soon">Soon</span>
          </article>
        ))}
      </div>
    </>
  );
}
