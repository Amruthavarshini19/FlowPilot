import "@testing-library/jest-dom/vitest";

// jsdom lacks these browser APIs that the landing page and router use.
class IO {
  observe() {}
  unobserve() {}
  disconnect() {}
}
Object.assign(globalThis, { IntersectionObserver: IO });
window.scrollTo = () => {};

import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";
afterEach(() => cleanup());
