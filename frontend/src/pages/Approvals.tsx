import { useState } from "react";
import { Check, Inbox, X } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { Badge, Button } from "@/components/ui";
import { FormError } from "@/components/forms";
import { ago } from "@/components/run";
import { api, type ApprovalItem } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useApprovals, useWs } from "@/lib/queries";
import { DECISION_LABEL, DECISION_TONE } from "./ApprovePage";

function ApprovalCard({ a }: { a: ApprovalItem }) {
  const { base } = useWs();
  const qc = useQueryClient();
  const [comment, setComment] = useState("");
  const decide = useMutation({
    mutationFn: (decision: "approved" | "rejected") =>
      api<ApprovalItem>(`${base}/approvals/${a.id}/decide`, { method: "POST", body: { decision, comment: comment || null } }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["approvals", base] });
      void qc.invalidateQueries({ queryKey: ["runs", base] });
    },
  });
  return (
    <article className="panel approvalItem">
      <header>
        <div>
          <h3>{a.title}</h3>
          <small>
            {a.workflow_name} · {a.run_id && <Link to={`/runs/${a.run_id}`}>{a.run_id}</Link>} · asked {ago(a.requested_at)} of {a.approver_email}
            {a.escalated && a.backup_email ? `, passed to ${a.backup_email}` : ""}
            {a.is_test ? " · test run" : ""}
          </small>
        </div>
        <Badge tone={DECISION_TONE[a.status]}>{DECISION_LABEL[a.status]}</Badge>
      </header>
      {a.details && <p className="approvalDetails">{a.details}</p>}
      {a.status === "pending" ? (
        a.can_decide ? (
          <div className="approvalActions">
            <input aria-label="Comment" placeholder="Comment (optional)" value={comment} maxLength={1000} onChange={(e) => setComment(e.target.value)} />
            <Button onClick={() => decide.mutate("approved")} disabled={decide.isPending}>
              <Check /> Approve
            </Button>
            <Button variant="danger" onClick={() => decide.mutate("rejected")} disabled={decide.isPending}>
              <X /> Reject
            </Button>
          </div>
        ) : (
          <p className="pageNote">Waiting for {a.approver_email}{a.backup_email ? ` or ${a.backup_email}` : ""}. Decide by {formatDateTime(a.expires_at)}.</p>
        )
      ) : (
        <p className="pageNote">
          {a.decided_by ? `${a.decided_by} · ${a.decided_via} · ` : ""}
          {a.decided_at ? formatDateTime(a.decided_at) : ""}
          {a.comment ? ` · “${a.comment}”` : ""}
        </p>
      )}
      <FormError error={decide.error} />
    </article>
  );
}

export function Approvals() {
  const navigate = useNavigate();
  const { canEdit } = useWs();
  const [tab, setTab] = useState<"pending" | "done">("pending");
  const q = useApprovals(tab);
  const items = q.data?.items ?? [];
  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Approvals</h1>
          <p>Requests from your workflows' “Wait for approval” steps. Approvers can also decide from the email; both are recorded.</p>
        </div>
      </div>
      <div className="tabs" role="tablist">
        {(["pending", "done"] as const).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>
            {t === "pending" ? "Waiting" : "Decided"}
            {t === "pending" && (q.data?.pending_for_me ?? 0) > 0 && tab === "pending" && <b className="count">{q.data!.pending_for_me}</b>}
          </button>
        ))}
      </div>
      {q.isLoading && <p className="emptyNote">Loading…</p>}
      {q.isSuccess && items.length === 0 && (
        <div className="panel emptyState">
          <Inbox />
          <p>{tab === "pending" ? "Nothing is waiting for a decision." : "No decisions yet."}</p>
          <small>
            Add a “Wait for approval” step to any workflow. The request lands here and in the approver's inbox, with reminders and a backup approver if
            nobody decides.
          </small>
          {canEdit && (
            <div className="emptyActions">
              <Button variant="secondary" onClick={() => navigate("/templates?open=leave_approval")}>
                See the Leave approval template
              </Button>
            </div>
          )}
        </div>
      )}
      <div className="approvalList">
        {items.map((a) => (
          <ApprovalCard key={a.id} a={a} />
        ))}
      </div>
    </>
  );
}
