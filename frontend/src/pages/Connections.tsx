import { useEffect, useState } from "react";
import { Check, KeyRound, Plus, RefreshCcw, ShieldCheck, Sparkles, Trash2 } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Badge, BrandLogo, Button, type BrandName } from "@/components/ui";
import { FormError } from "@/components/forms";
import { ago } from "@/components/run";
import { api, type ConnectionInfo } from "@/lib/api";
import { useAiStatus, useConnections, useWs } from "@/lib/queries";

const LATER: BrandName[] = ["WhatsApp", "Razorpay", "Zoho", "Tally", "Shopify", "Paytm"];

export function Connections() {
  const qc = useQueryClient();
  const { base, canEdit, isAdmin } = useWs();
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
  const all = conns.data?.items ?? [];
  const items = all.filter((c) => c.provider === "google");
  const slackItems = all.filter((c) => c.provider === "slack");
  const secretItems = all.filter((c) => c.provider === "secret");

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

      <h2 className="sectionLabel">Slack</h2>
      <div className="integrationGrid">
        {slackItems.map((c) => (
          <article className="panel connectionCard" key={c.id}>
            <BrandLogo name="Slack" labelled />
            <div>
              <h3>Slack · {c.account}</h3>
              <p>{c.status === "healthy" ? (c.last_used_at ? `Last posted ${ago(c.last_used_at)}` : `Connected ${ago(c.connected_at)}`) : c.last_error}</p>
            </div>
            <Badge tone={c.status === "healthy" ? "success" : "error"}>{c.status === "healthy" ? "Connected" : "Reconnect needed"}</Badge>
            {canEdit && (
              <div className="cardActions">
                <Button variant="ghost" aria-label={`Remove ${c.account}`}
                  onClick={() => window.confirm(`Remove ${c.account}? Workflows posting there will fail until you connect it again.`) && remove.mutate(c.id)}>
                  <Trash2 />
                </Button>
              </div>
            )} {/* prettier-ignore */}
          </article>
        ))}
        {canEdit && <SlackForm />}
      </div>

      <h2 className="sectionLabel">Secrets</h2>
      <p className="pageNote">API keys and tokens for the HTTP request step. Use them as <code>{"{{ secrets.NAME }}"}</code> in a URL, header or body. They're encrypted, never shown again, and hidden as •••• in run logs.</p>
      <div className="integrationGrid">
        {secretItems.map((c) => (
          <article className="panel connectionCard" key={c.id}>
            <span className="iconTile"><KeyRound /></span>
            <div>
              <h3 className="mono">{c.account}</h3>
              <p>Saved {ago(c.last_checked_at ?? c.connected_at)}</p>
            </div>
            <Badge>Hidden</Badge>
            {isAdmin && (
              <div className="cardActions">
                <Button variant="ghost" aria-label={`Remove ${c.account}`}
                  onClick={() => window.confirm(`Remove the secret ${c.account}? Steps using it will fail.`) && remove.mutate(c.id)}>
                  <Trash2 />
                </Button>
              </div>
            )} {/* prettier-ignore */}
          </article>
        ))}
        {isAdmin ? <SecretForm /> : secretItems.length === 0 && <p className="emptyNote">No secrets yet. Admins can add them.</p>}
      </div>

      <h2 className="sectionLabel">FlowPilot AI</h2>
      <AiCard />

      <h2 className="sectionLabel">Coming later</h2>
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

/** The AI provider (Groq) is set up by whoever runs FlowPilot; this shows whether it works and this month's use. */
function AiCard() {
  const [check, setCheck] = useState(false);
  const status = useAiStatus(check);
  const s = status.data;
  const c = s?.check;
  const ok = c ? c.ok : s?.configured;
  return (
    <div className="integrationGrid">
      <article className="panel connectionCard">
        <span className="iconTile">
          <Sparkles />
        </span>
        <div>
          <h3>FlowPilot AI{c?.model || s?.model ? ` · ${c?.model ?? s?.model}` : ""}</h3>
          <p>
            {!s ? "Checking…" : c ? c.message : s.configured ? "Generate workflows, classify, summarise, extract and explain failures." : "Not set up: GROQ_API_KEY is missing on the server."}
          </p>
          {s && (
            <div className="aiUsage">
              <meter min={0} max={s.limit || 1} value={s.used} low={(s.limit || 1) * 0.7} high={(s.limit || 1) * 0.9} optimum={0} />
              <span>
                {s.used.toLocaleString("en-IN")} of {s.limit.toLocaleString("en-IN")} AI calls this month
              </span>
            </div>
          )}
        </div>
        <Badge tone={ok ? "success" : s ? "error" : "neutral"}>{ok ? "Ready" : s ? "Not working" : "…"}</Badge>
        <div className="cardActions">
          <Button variant="ghost" onClick={() => (check ? status.refetch() : setCheck(true))} disabled={status.isFetching} aria-label="Check the AI connection">
            <RefreshCcw />
          </Button>
        </div>
      </article>
    </div>
  );
}

function SlackForm() {
  const { base } = useWs();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [label, setLabel] = useState("#flowpilot-alerts");
  const [url, setUrl] = useState("");
  const add = useMutation({
    mutationFn: () => api<ConnectionInfo>(`${base}/connections/slack`, { method: "POST", body: { label, webhook_url: url } }),
    onSuccess: () => {
      setUrl("");
      setOpen(false);
      void qc.invalidateQueries({ queryKey: ["connections"] });
    },
  });
  if (!open)
    return (
      <button type="button" className="panel connectionCard addCard" onClick={() => setOpen(true)}>
        <Plus /> Connect a Slack channel
      </button>
    );
  return (
    <form className="panel connectionForm" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
      <h3>Connect a Slack channel</h3>
      <p>In Slack: create an app at api.slack.com/apps, turn on <b>Incoming Webhooks</b>, add one for your channel and copy its link.</p>
      <label htmlFor="slack-label">Channel name (for your reference)</label>
      <input id="slack-label" value={label} onChange={(e) => setLabel(e.target.value)} required maxLength={80} />
      <label htmlFor="slack-url">Webhook link</label>
      <input id="slack-url" type="password" autoComplete="off" placeholder="https://hooks.slack.com/services/…" value={url} onChange={(e) => setUrl(e.target.value)} required />
      <small>FlowPilot posts a short hello to check the link, then stores it encrypted. It's never shown again.</small>
      <FormError error={add.error} />
      <div className="cardActions">
        <Button type="submit" disabled={add.isPending}>{add.isPending ? "Checking…" : "Connect"}</Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </form>
  ); // prettier-ignore
}

function SecretForm() {
  const { base } = useWs();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [value, setValue] = useState("");
  const save = useMutation({
    mutationFn: () => api<ConnectionInfo>(`${base}/connections/secrets/${encodeURIComponent(name)}`, { method: "PUT", body: { value } }),
    onSuccess: () => {
      setName("");
      setValue("");
      setOpen(false);
      void qc.invalidateQueries({ queryKey: ["connections"] });
    },
  });
  if (!open)
    return (
      <button type="button" className="panel connectionCard addCard" onClick={() => setOpen(true)}>
        <Plus /> Add or replace a secret
      </button>
    );
  return (
    <form className="panel connectionForm" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <h3>Add or replace a secret</h3>
      <label htmlFor="secret-name">Name</label>
      <input id="secret-name" className="mono" placeholder="RAZORPAY_KEY" value={name} onChange={(e) => setName(e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, "_"))} required maxLength={50} />
      <label htmlFor="secret-value">Value</label>
      <input id="secret-value" type="password" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} required />
      <small>Saving a name that already exists replaces its value.</small>
      <FormError error={save.error} />
      <div className="cardActions">
        <Button type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save secret"}</Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </form>
  ); // prettier-ignore
}
