import { useState } from "react";
import { AlertTriangle, Eye, EyeOff } from "lucide-react";
import { ApiError } from "@/lib/api";

/** Message shown above a form's submit button. */
export function FormError({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof ApiError ? error.message : "Something went wrong. Check your connection and try again.";
  return (
    <p className="formError" role="alert">
      <AlertTriangle /> {message}
    </p>
  );
}

export function FieldError({ message }: { message?: string }) {
  return message ? <span className="fieldError">{message}</span> : null;
}

export function PasswordInput({
  value,
  onChange,
  autoComplete,
  id,
  invalid,
}: {
  value: string;
  onChange: (v: string) => void;
  autoComplete: "current-password" | "new-password";
  id: string;
  invalid?: boolean;
}) {
  const [shown, setShown] = useState(false);
  return (
    <div className={invalid ? "inputIcon invalid" : "inputIcon"}>
      <input
        id={id}
        type={shown ? "text" : "password"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete={autoComplete}
        required
        minLength={autoComplete === "new-password" ? 8 : undefined}
        aria-invalid={invalid || undefined}
      />
      <button type="button" className="revealButton" onClick={() => setShown((s) => !s)} aria-label={shown ? "Hide password" : "Show password"}>
        {shown ? <EyeOff /> : <Eye />}
      </button>
    </div>
  );
}

/** 0 = too short, 1 = weak, 2 = fair, 3 = strong. */
export function passwordScore(pw: string): 0 | 1 | 2 | 3 {
  if (pw.length < 8) return 0;
  const variety = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(pw)).length;
  if (pw.length >= 14 || (pw.length >= 10 && variety >= 3)) return 3;
  if (pw.length >= 10 || variety >= 3) return 2;
  return 1;
}

export function PasswordStrength({ password }: { password: string }) {
  if (!password) return null;
  const score = passwordScore(password);
  const label = ["At least 8 characters", "Weak password", "Fair password", "Strong password"][score];
  return (
    <div className={`strength s${score}`} aria-live="polite">
      {[1, 2, 3].map((n) => (
        <i key={n} className={score >= n ? "on" : ""} />
      ))}
      <span>{label}</span>
    </div>
  );
}
