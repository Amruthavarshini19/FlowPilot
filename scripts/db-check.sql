\pset pager off
\echo == members
select u.email, m.role, m.status, m.created_at from memberships m join users u on u.id=m.user_id order by m.created_at;
\echo == invitations
select email, role, accepted_at, revoked_at from invitations order by last_sent_at;
\echo == approvals
select title, status, decided_by_email, decided_via, comment, decided_at from approvals order by created_at;
\echo == refund runs
select r.id, r.status, r.created_at, r.finished_at from runs r join workflows w on w.id=r.workflow_id where w.name='Refund approval' order by r.created_at;
\echo == refund steps (latest run)
select s.sequence, s.node_id, s.status, s.output::text from step_runs s where s.run_id=(select r.id from runs r join workflows w on w.id=r.workflow_id where w.name='Refund approval' order by r.created_at desc limit 1) order by s.sequence;
\echo == connections
select provider, account, status, last_error, connected_at from connections order by connected_at;
\echo == audit (latest 20)
select a.created_at, u.email, a.action, left(a.summary::text,120) from audit_logs a left join users u on u.id=a.actor_id order by a.created_at desc limit 20;
\echo == ai calls (latest 12)
select created_at, kind, status, model, attempts, input_tokens, output_tokens, latency_ms, left(error,80) as error from ai_calls order by created_at desc limit 12;
\echo == what the AI was sent for the kurta enquiry (card number must be gone)
select position('4111' in request::text) as card_digits_found, position('[card number removed]' in request::text) as removed_marker from ai_calls where request::text like '%kurtas%' and kind='classify' limit 1;
