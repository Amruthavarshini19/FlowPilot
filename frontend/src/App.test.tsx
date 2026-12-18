import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { meWith, mockApi, renderApp } from "@/test/render";

afterEach(() => vi.restoreAllMocks());

describe("routing and access", () => {
  it("shows the landing page to everyone", async () => {
    mockApi(null);
    renderApp("/");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Automate your work");
  });

  it("sends logged-out visitors from app pages to login", async () => {
    mockApi(null);
    renderApp("/runs");
    expect(await screen.findByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
  });

  it("sends unverified users to email verification", async () => {
    mockApi(meWith({ verified: false }));
    renderApp("/dashboard");
    expect(await screen.findByRole("heading", { name: "Verify your email" })).toBeInTheDocument();
    expect(screen.getByText("priya@madrasthreads.in")).toBeInTheDocument();
  });

  it("sends verified users without a workspace to onboarding", async () => {
    mockApi(meWith({ workspaces: [] }));
    renderApp("/dashboard");
    expect(await screen.findByRole("heading", { name: "Create your workspace" })).toBeInTheDocument();
  });

  it("opens app pages directly by URL for a complete account", async () => {
    mockApi(meWith());
    renderApp("/runs");
    expect(await screen.findByRole("heading", { name: "Runs" })).toBeInTheDocument();
    expect(screen.getAllByText("Madras Threads").length).toBeGreaterThan(0);
  });

  it("keeps signed-in users away from the login page", async () => {
    mockApi(meWith());
    renderApp("/login");
    expect(await screen.findByRole("heading", { name: /Priya$/ })).toBeInTheDocument();
  });

  it("lists real team members", async () => {
    mockApi(meWith(), {
      "/workspaces/ws1/members": [
        { user_id: "u1", name: "Priya Raman", email: "priya@madrasthreads.in", role: "admin", status: "active", joined_at: "2026-12-18T10:00:00Z" },
      ],
    });
    renderApp("/team");
    expect(await screen.findByText("Priya Raman (you)")).toBeInTheDocument();
    expect(screen.getByText("18 Dec 2026")).toBeInTheDocument();
  });
});
