import { useState } from "react";
import { ArrowRight, Check, KeyRound, Mail } from "lucide-react";
import { useMutation } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { Button, IconTile } from "@/components/ui";
import { FieldError, FormError, PasswordInput, PasswordStrength } from "@/components/forms";
import { ApiError, api } from "@/lib/api";
import { AuthLayout } from "./AuthLayout";

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const send = useMutation({
    mutationFn: () => api<{ message: string }>("/auth/forgot-password", { method: "POST", body: { email } }),
  });

  return (
    <AuthLayout title="Locked out?" subtitle="It happens. We'll email you a secure link to choose a new password.">
      {send.isSuccess ? (
        <div className="formCard">
          <IconTile tone="green">
            <Mail />
          </IconTile>
          <h2>Check your inbox</h2>
          <p>
            If an account exists for <b>{email}</b>, a reset link is on its way. It works for 1 hour.
          </p>
          <small>
            <Link to="/login">Back to log in</Link>
          </small>
        </div>
      ) : (
        <form
          className="formCard"
          onSubmit={(e) => {
            e.preventDefault();
            send.mutate();
          }}
        >
          <IconTile>
            <KeyRound />
          </IconTile>
          <h2>Reset your password</h2>
          <p>Enter the email you signed up with.</p>
          <label htmlFor="email">Work email</label>
          <input id="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <FormError error={send.error} />
          <Button type="submit" className="full" disabled={send.isPending}>
            {send.isPending ? "Sending…" : "Send reset link"} <ArrowRight />
          </Button>
          <small>
            Remembered it? <Link to="/login">Log in</Link>
          </small>
        </form>
      )}
    </AuthLayout>
  );
}

export function ResetPassword() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [password, setPassword] = useState("");
  const reset = useMutation({
    mutationFn: () => api<void>("/auth/reset-password", { method: "POST", body: { token, password } }),
  });
  const fields = reset.error instanceof ApiError ? reset.error.fieldErrors : {};

  if (!token) {
    return (
      <AuthLayout>
        <div className="formCard">
          <h2>This link is incomplete</h2>
          <p>Open the link from your email again, or request a new one.</p>
          <Link className="button primary full" to="/forgot-password">
            Request a new link
          </Link>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Choose a new password." subtitle="You'll be signed out of every other device for safety.">
      {reset.isSuccess ? (
        <div className="formCard">
          <IconTile tone="green">
            <Check />
          </IconTile>
          <h2>Password updated</h2>
          <p>You can now log in with your new password.</p>
          <Link className="button primary full" to="/login">
            Log in <ArrowRight />
          </Link>
        </div>
      ) : (
        <form
          className="formCard"
          onSubmit={(e) => {
            e.preventDefault();
            reset.mutate();
          }}
        >
          <h2>Set a new password</h2>
          <p>Use at least 8 characters.</p>
          <label htmlFor="password">New password</label>
          <PasswordInput id="password" value={password} onChange={setPassword} autoComplete="new-password" invalid={!!fields.password} />
          <PasswordStrength password={password} />
          <FieldError message={fields.password} />
          <FormError error={Object.keys(fields).length ? null : reset.error} />
          {reset.error instanceof ApiError && reset.error.code === "reset_invalid" && (
            <small>
              <Link to="/forgot-password">Request a new link</Link>
            </small>
          )}
          <Button type="submit" className="full" disabled={reset.isPending}>
            {reset.isPending ? "Saving…" : "Save new password"} <ArrowRight />
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
