import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useEffect } from "react";
import { Button, GoogleLogo } from "@/components/ui";
import { api, type Me } from "@/lib/api";
import { pendingInvite } from "@/lib/invite";
import { useSetMe } from "@/lib/session";
import { nextPathFor } from "./routing";

/** "Continue with Google": a full-page trip to Google and back (the server sets the login cookies). */
export function GoogleButton() {
  const providers = useQuery({ queryKey: ["auth-providers"], queryFn: () => api<{ google: boolean }>("/auth/providers"), staleTime: 300_000 });
  const error = new URLSearchParams(window.location.search).get("google_error");
  if (!providers.data?.google) return null;
  const invite = pendingInvite();
  const href = `/api/v1/auth/google/start${invite ? `?next=${encodeURIComponent(`/invite/${invite}`)}` : ""}`;
  return (
    <>
      {error && <p className="formError">{error}</p>}
      <Button variant="secondary" className="full" onClick={() => window.location.assign(href)}>
        <GoogleLogo /> Continue with Google
      </Button>
      <div className="divider">
        <span>or continue with email</span>
      </div>
    </>
  );
}

/** Where Google sends people back to: load who they are, then go where they belong. */
export function GoogleDone() {
  const navigate = useNavigate();
  const setMe = useSetMe();
  useEffect(() => {
    const next = new URLSearchParams(window.location.search).get("next") ?? "";
    api<Me>("/me")
      .then((me) => {
        setMe(me);
        navigate(next && next.startsWith("/") && !next.startsWith("//") ? next : nextPathFor(me), { replace: true });
      })
      .catch(() => navigate("/login?google_error=" + encodeURIComponent("Couldn't finish signing in. Please try again."), { replace: true }));
  }, [navigate, setMe]);
  return <p className="emptyNote">Signing you in…</p>;
}
