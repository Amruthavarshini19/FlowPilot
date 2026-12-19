import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { useMutation } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui";
import { GoogleButton } from "./GoogleButton";
import { FormError, PasswordInput } from "@/components/forms";
import { api, type Me } from "@/lib/api";
import { useSetMe } from "@/lib/session";
import { AuthLayout } from "./AuthLayout";
import { nextPathFor } from "./routing";

export function Login() {
  const navigate = useNavigate();
  const setMe = useSetMe();
  const [email, setEmail] = useState(() => new URLSearchParams(window.location.search).get("email") ?? "");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);

  const login = useMutation({
    mutationFn: () => api<Me>("/auth/login", { method: "POST", body: { email, password, remember } }),
    onSuccess: (me) => {
      setMe(me);
      navigate(nextPathFor(me), { replace: true });
    },
  });

  return (
    <AuthLayout>
      <form
        className="formCard"
        onSubmit={(e) => {
          e.preventDefault();
          login.mutate();
        }}
      >
        <h2>Welcome back</h2>
        <p>Log in to your FlowPilot workspace.</p>
        <GoogleButton />
        <label htmlFor="email">Work email</label>
        <input id="email" type="email" autoComplete="email" placeholder="priya@company.in" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <div className="passwordLabel">
          <label htmlFor="password">Password</label>
          <Link to="/forgot-password">Forgot password?</Link>
        </div>
        <PasswordInput id="password" value={password} onChange={setPassword} autoComplete="current-password" />
        <label className="checkbox">
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> Remember me for 30 days
        </label>
        <FormError error={login.error} />
        <Button type="submit" className="full" disabled={login.isPending}>
          {login.isPending ? "Logging in…" : "Log in"} <ArrowRight />
        </Button>
        <small>
          New to FlowPilot? <Link to="/signup">Create an account</Link>
        </small>
      </form>
    </AuthLayout>
  );
}
