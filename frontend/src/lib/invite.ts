/** Remembers an invitation link while someone signs up or logs in, so they land back on it afterwards. */
const KEY = "flowpilot.invite";

export function rememberInvite(token: string) {
  try {
    sessionStorage.setItem(KEY, token);
  } catch {
    /* storage can be unavailable (private mode); the link still works if opened again */
  }
}

export function pendingInvite(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function forgetInvite() {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    /* nothing to do */
  }
}
