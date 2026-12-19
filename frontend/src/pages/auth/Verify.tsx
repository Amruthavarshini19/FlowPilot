import { useEffect, useRef, useState } from "react";
import { ArrowRight, Mail } from "lucide-react";
import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { nextPathFor } from "./routing";
import { Button, IconTile } from "@/components/ui";
import { FormError } from "@/components/forms";
import { ApiError, api, type Me } from "@/lib/api";
import { useLogout, useMe, useSetMe } from "@/lib/session";
import { AuthLayout } from "./AuthLayout";

const LENGTH = 6;
const RESEND_SECONDS = 30;

export function Verify() {
  const navigate = useNavigate();
  const { data: me } = useMe();
  const setMe = useSetMe();
  const logout = useLogout();
  const [digits, setDigits] = useState<string[]>(Array(LENGTH).fill(""));
  const [cooldown, setCooldown] = useState(RESEND_SECONDS);
  const [shake, setShake] = useState(false);
  const inputs = useRef<Array<HTMLInputElement | null>>([]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  const verify = useMutation({
    mutationFn: (code: string) => api<Me>("/auth/verify-email", { method: "POST", body: { code } }),
    onSuccess: (data) => {
      setMe(data);
      navigate(nextPathFor(data), { replace: true });
    },
    onError: () => {
      setShake(true);
      setTimeout(() => setShake(false), 350);
      setDigits(Array(LENGTH).fill(""));
      inputs.current[0]?.focus();
    },
  });

  const resend = useMutation({
    mutationFn: () => api<{ retry_after: number }>("/auth/resend-code", { method: "POST" }),
    onSuccess: (r) => {
      setCooldown(r.retry_after);
      verify.reset();
    },
    onError: (err) => {
      if (err instanceof ApiError && err.retryAfter) setCooldown(err.retryAfter);
    },
  });

  const submit = (next: string[]) => {
    const code = next.join("");
    if (code.length === LENGTH && !verify.isPending) verify.mutate(code);
  };

  const setDigit = (index: number, raw: string) => {
    const clean = raw.replace(/\D/g, "");
    if (clean.length > 1) {
      // Pasted or autofilled code.
      const next = clean.slice(0, LENGTH).padEnd(LENGTH, "").split("").slice(0, LENGTH);
      while (next.length < LENGTH) next.push("");
      setDigits(next);
      inputs.current[Math.min(clean.length, LENGTH) - 1]?.focus();
      submit(next);
      return;
    }
    const next = [...digits];
    next[index] = clean;
    setDigits(next);
    if (clean && index < LENGTH - 1) inputs.current[index + 1]?.focus();
    submit(next);
  };

  const locked = verify.error instanceof ApiError && ["code_locked", "code_expired"].includes(verify.error.code);

  return (
    <AuthLayout title="One last step." subtitle="Verify your email to keep your workspace secure.">
      <form
        className="formCard"
        onSubmit={(e) => {
          e.preventDefault();
          submit(digits);
        }}
      >
        <IconTile tone="green">
          <Mail />
        </IconTile>
        <h2>Verify your email</h2>
        <p>
          We sent a 6-digit code to <b>{me?.user.email}</b>
        </p>
        <div className={shake ? "otp shake" : "otp"} role="group" aria-label="Verification code">
          {digits.map((d, i) => (
            <input
              key={i}
              ref={(el) => {
                inputs.current[i] = el;
              }}
              value={d}
              inputMode="numeric"
              autoComplete={i === 0 ? "one-time-code" : "off"}
              aria-label={`Digit ${i + 1}`}
              maxLength={i === 0 ? LENGTH : 1}
              autoFocus={i === 0}
              disabled={verify.isPending}
              onChange={(e) => setDigit(i, e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Backspace" && !digits[i] && i > 0) inputs.current[i - 1]?.focus();
              }}
            />
          ))}
        </div>
        <FormError error={verify.error ?? resend.error} />
        <Button type="submit" className="full" disabled={verify.isPending || locked || digits.join("").length < LENGTH}>
          {verify.isPending ? "Checking…" : "Verify email"} <ArrowRight />
        </Button>
        <small>
          {cooldown > 0 ? (
            <>Resend code in 0:{String(cooldown).padStart(2, "0")}</>
          ) : (
            <button type="button" onClick={() => resend.mutate()} disabled={resend.isPending}>
              Send a new code
            </button>
          )}
          {" · "}
          <button type="button" onClick={() => logout.mutate()}>
            Use a different email
          </button>
        </small>
      </form>
    </AuthLayout>
  );
}
