/** India-first formatting: IST, DD MMM YYYY, and lakh/crore number grouping. */

export const DEFAULT_TZ = "Asia/Kolkata";

const tzLabel = (tz: string) => (tz === DEFAULT_TZ ? "IST" : tz);

/** "18 Dec 2026" */
export function formatDate(value: string | Date, tz = DEFAULT_TZ): string {
  return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric", timeZone: tz })
    .format(new Date(value))
    .replace(/,/g, "");
}

/** "18 Dec 2026, 4:05 PM IST" */
export function formatDateTime(value: string | Date, tz = DEFAULT_TZ): string {
  const d = new Date(value);
  const time = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: tz })
    .format(d)
    .toUpperCase();
  return `${formatDate(d, tz)}, ${time} ${tzLabel(tz)}`;
}

/** "₹1,25,000" or "₹8,450.50". Amounts from the API arrive in paise to avoid rounding errors. */
export function formatINRFromPaise(paise: number): string {
  const rupees = paise / 100;
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: Number.isInteger(rupees) ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(rupees);
}

/** "1,25,000" */
export const formatNumber = (n: number) => new Intl.NumberFormat("en-IN").format(n);

export function greeting(now = new Date(), tz = DEFAULT_TZ): string {
  const hour = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hour12: false, timeZone: tz }).format(now));
  if (hour < 5) return "Working late";
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

export const firstName = (name: string) => name.trim().split(/\s+/)[0] ?? name;

export const initials = (name: string) =>
  name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");

export const roleLabel = { admin: "Admin", editor: "Editor", viewer: "Viewer" } as const;
export const planLabel = { starter: "Starter", pro: "Pro", business: "Business" } as const;
