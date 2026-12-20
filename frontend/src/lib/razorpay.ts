/** Razorpay's own checkout (card, UPI, net banking). Card and bank details go to Razorpay, never to FlowPilot. */

import type { CheckoutOrder } from "@/lib/api";

export type CheckoutSuccess = {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
};
type Instance = {
  open: () => void;
  on: (event: string, cb: (r: { error?: { description?: string } }) => void) => void;
};
type Ctor = new (options: Record<string, unknown>) => Instance;

const SRC = "https://checkout.razorpay.com/v1/checkout.js";
let loading: Promise<Ctor> | null = null;

function load(): Promise<Ctor> {
  const w = window as unknown as { Razorpay?: Ctor };
  if (w.Razorpay) return Promise.resolve(w.Razorpay);
  loading ??= new Promise<Ctor>((resolve, reject) => {
    const s = document.createElement("script");
    s.src = SRC;
    s.async = true;
    s.onload = () =>
      w.Razorpay ? resolve(w.Razorpay) : reject(new Error("Razorpay checkout didn't load."));
    s.onerror = () => {
      loading = null;
      reject(
        new Error("Couldn't load Razorpay checkout. Check your internet connection and try again."),
      );
    };
    document.body.appendChild(s);
  });
  return loading;
}

/**
 * Opens checkout for an order. Resolves with what Razorpay returns on success (to be verified by our server),
 * or null if the person closed checkout. `onFailed` reports a failed attempt; they can retry inside checkout.
 */
export async function openCheckout(
  order: CheckoutOrder,
  onFailed: (reason: string) => void,
): Promise<CheckoutSuccess | null> {
  const Razorpay = await load();
  return new Promise((resolve) => {
    const rzp = new Razorpay({
      key: order.checkout.key,
      order_id: order.checkout.order_id,
      amount: order.checkout.amount,
      currency: order.checkout.currency,
      name: order.checkout.name,
      description: order.checkout.description,
      prefill: order.checkout.prefill,
      notes: order.checkout.notes,
      theme: { color: "#d6598f" },
      handler: (r: CheckoutSuccess) => resolve(r),
      modal: { ondismiss: () => resolve(null), confirm_close: true },
    });
    rzp.on("payment.failed", (r) => onFailed(r.error?.description || "The payment failed."));
    rzp.open();
  });
}
