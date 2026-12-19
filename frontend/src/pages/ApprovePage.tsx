import { useState } from "react";
import { Check, ShieldCheck, X } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";
import { Badge, Button, IconTile } from "@/components/ui";
import { FormError } from "@/components/forms";
import { ApiError, api, type ApprovalItem } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { AuthLayout } from "./auth/AuthLayout";

export const DECISION_LABEL: Record<ApprovalItem["status"], string> = {
  pending: "Waiting for a decision",
  approved: "Approved",
  rejected: "Rejected",
  expired: "Closed without a decision",
  cancelled: "No longer needed",
};
export const DECISION_TONE: Record<ApprovalItem["status"], string> = {
  pending: "warning",
  approved: "success",
  rejected: "error",
  expired: "neutral",
  cancelled: "neutral",
};

/** /approve/:token — the page behind the Approve / Reject buttons in an approval email. No login needed. */
export function ApprovePage() {
  const { token = "" } = useParams();
  const [params] = useSearchParams();
  const qc = useQueryClient();
  const suggested = params.get("decision") === "rejected" ? "rejected" : "approved";
  const [comment, setComment] = useState("");
  const q = useQuery({ queryKey: ["approval-link", token], queryFn: () => api<ApprovalItem>(`/approvals/${token}`), retry: false });
  const decide = useMutation({
    mutationFn: (decision: "approved" | "rejected") =>
      api<ApprovalItem>(`/approvals/${token}`, { method: "POST", body: { decision, comment: comment || null } }),
    onSuccess: (data) => qc.setQueryData(["approval-link", token], data),
  });
  const a = q.data;

  return (
    <AuthLayout title={<>A request is waiting <em>for you.</em></>} subtitle="Every decision is recorded with who made it and when.">
      <div className="formCard approveCard">
        <IconTile>
          <ShieldCheck />
        </IconTile>
        {q.isLoading && <p>Loading the request…</p>}
        {q.isError && (
          <>
            <h2>This link doesn't work</h2>
            <p>{q.error instanceof ApiError ? q.error.message : "Something went wrong."}</p>
          </>
        )}
        {a && (
          <>
            <Badge tone={DECISION_TONE[a.status]}>{DECISION_LABEL[a.status]}</Badge>
            <h2>{a.title}</h2>
            {a.is_test && <p className="hint">This came from a test run, so deciding only affects that test.</p>}
            {a.details && <p className="approvalDetails">{a.details}</p>}
            <dl className="approvalMeta">
              <dt>Workflow</dt>
              <dd>{a.workflow_name} · {a.run_id}</dd>
              <dt>Asked of</dt>
              <dd>{a.approver_email}{a.escalated && a.backup_email ? `, then ${a.backup_email}` : ""}</dd>
              <dt>{a.status === "pending" ? "Decide by" : "Decided"}</dt>
              <dd>{formatDateTime(a.status === "pending" ? a.expires_at : (a.decided_at ?? a.expires_at))}</dd>
              {a.decided_by && (
                <>
                  <dt>By</dt>
                  <dd>{a.decided_by} ({a.decided_via})</dd>
                </>
              )}
              {a.comment && (
                <>
                  <dt>Comment</dt>
                  <dd>{a.comment}</dd>
                </>
              )}
            </dl>
            {a.status === "pending" && (
              <>
                <label htmlFor="comment">Comment (optional)</label>
                <textarea id="comment" rows={3} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)}
                  placeholder={suggested === "rejected" ? "Why not? The requester will see this." : "Anything the requester should know?"} />
                <div className="approveButtons">
                  <Button variant={suggested === "approved" ? "primary" : "secondary"} onClick={() => decide.mutate("approved")} disabled={decide.isPending}>
                    <Check /> Approve
                  </Button>
                  <Button variant={suggested === "rejected" ? "danger" : "secondary"} onClick={() => decide.mutate("rejected")} disabled={decide.isPending}>
                    <X /> Reject
                  </Button>
                </div>
                <small>Deciding as {a.you}. The workflow continues straight away.</small>
              </>
            )} {/* prettier-ignore */}
            <FormError error={decide.error} />
          </>
        )}
      </div>
    </AuthLayout>
  );
}
