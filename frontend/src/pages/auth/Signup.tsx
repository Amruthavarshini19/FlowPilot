import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { useMutation } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { Button, GoogleLogo } from "@/components/ui";
import { FieldError, FormError, PasswordInput, PasswordStrength } from "@/components/forms";
import { ApiError, api, type Me } from "@/lib/api";
import { useSetMe } from "@/lib/session";
import { AuthLayout } from "./AuthLayout";

export function Signup() {
  const navigate = useNavigate();
  const setMe = useSetMe();
  const [name, setName] = useState("");
  // An invitation link sends people here with their address filled in.
  const [email, setEmail] = useState(() => new URLSearchParams(window.location.search).get("email") ?? "");
  const [password, setPassword] = useState("");
  const [agreed, setAgreed] = useState(false);

  const signup = useMutation({
    mutationFn: () => api<Me>("/auth/signup", { method: "POST", body: { name, email, password } }),
    onSuccess: (me) => {
      setMe(me);
      navigate("/verify", { replace: true });
    },
  });
  const fields = signup.error instanceof ApiError ? signup.error.fieldErrors : {};
  const taken = signup.error instanceof ApiError && signup.error.code === "email_taken";

  return (
    <AuthLayout>
      <form
        className="formCard"
        onSubmit={(e) => {
          e.preventDefault();
          signup.mutate();
        }}
      >
        <h2>Create your free account</h2>
        <p>No credit card needed. Start with 100 free runs a month.</p>
        <Button variant="secondary" className="full" disabled title="Google sign-in is coming soon">
          <GoogleLogo /> Continue with Google <small className="soon">Soon</small>
        </Button>
        <div className="divider">
          <span>or continue with email</span>
        </div>
        <label htmlFor="name">Full name</label>
        <input id="name" autoComplete="name" placeholder="Priya Raman" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} />
        <FieldError message={fields.name} />
        <label htmlFor="email">Work email</label>
        <input id="email" type="email" autoComplete="email" placeholder="priya@company.in" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <FieldError message={fields.email} />
        <label htmlFor="password">Password</label>
        <PasswordInput id="password" value={password} onChange={setPassword} autoComplete="new-password" invalid={!!fields.password} />
        <PasswordStrength password={password} />
        <FieldError message={fields.password} />
        <label className="checkbox">
          <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} required /> I agree to the Terms and Privacy Policy
        </label>
        {taken ? (
          <p className="formError" role="alert">
            An account with this email already exists. <Link to="/login">Log in instead</Link>
          </p>
        ) : (
          <FormError error={Object.keys(fields).length ? null : signup.error} />
        )}
        <Button type="submit" className="full" disabled={signup.isPending || !agreed}>
          {signup.isPending ? "Creating account…" : "Create account"} <ArrowRight />
        </Button>
        <small>
          Already have an account? <Link to="/login">Log in</Link>
        </small>
      </form>
    </AuthLayout>
  );
}
