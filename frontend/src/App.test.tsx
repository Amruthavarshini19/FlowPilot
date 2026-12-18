import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import App from "./App";

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

describe("routing", () => {
  it("renders the landing page at /", () => {
    renderAt("/");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Automate your work");
  });

  it("opens screens directly by URL", () => {
    renderAt("/runs");
    expect(screen.getByRole("heading", { name: "Runs" })).toBeInTheDocument();
  });

  it("redirects unknown URLs to the landing page", () => {
    renderAt("/does-not-exist");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Automate your work");
  });
});
