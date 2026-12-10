"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { API_BASE, HealthData } from "@/lib/api";
import { ProofMetricsDrawer } from "@/components/ProofMetricsDrawer";
import { ShortcutsModal } from "@/components/ShortcutsModal";

const PRIMARY_TABS = [
  {
    href: "/",
    label: "Research",
    match: (p: string) => p === "/" || p.startsWith("/company") || p === "/red-flags",
  },
  {
    href: "/tip",
    label: "Check a Tip",
    match: (p: string) => p.startsWith("/tip") || p === "/security-lab",
  },
  {
    href: "/portfolio",
    label: "Paper Portfolio",
    match: (p: string) => p.startsWith("/portfolio") || p === "/shock",
  },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [dark, setDark] = useState(false);
  const [health, setHealth] = useState<HealthData | null>(null);
  const [proofOpen, setProofOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);

  useEffect(() => {
    const saved = typeof window !== "undefined" ? localStorage.getItem("pramaan_theme") : null;
    const isDark = saved === "dark";
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);

    fetch(`${API_BASE}/api/health`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setHealth(d);
      })
      .catch(() => {});
  }, []);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("pramaan_theme", next ? "dark" : "light");
  };

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg)] text-[var(--fg)]">
      {/* Clean 3-tab top navigation bar + Proof & Metrics audit pill */}
      <header className="sticky top-0 z-30 bg-[var(--bg)] hairline-b">
        <div className="max-w-6xl mx-auto px-6 h-14 flex items-center justify-between gap-4">
          <div className="flex items-center gap-6 min-w-0">
            <Link
              href="/"
              className="font-serif-prose text-lg font-medium tracking-tight text-[var(--fg)] shrink-0"
            >
              Cite &amp; Invest
            </Link>
            <nav aria-label="Primary Navigation" className="flex items-center gap-1 sm:gap-2">
              {PRIMARY_TABS.map((tab) => {
                const active = tab.match(pathname);
                return (
                  <Link
                    key={tab.href}
                    href={tab.href}
                    className={`px-3 py-1.5 text-xs font-sans transition-colors border-b-2 ${
                      active
                        ? "border-[var(--fg)] font-semibold text-[var(--fg)]"
                        : "border-transparent muted-text hover:text-[var(--fg)]"
                    }`}
                  >
                    {tab.label}
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => setProofOpen(true)}
              className="px-3 py-1.5 text-[11px] font-mono-num hairline-border hover:bg-[var(--highlight-bg)] cursor-pointer flex items-center gap-1.5"
            >
              <span aria-hidden="true">■</span>
              <span>Proof &amp; Metrics</span>
            </button>
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle inverse dark mode"
              className="px-2.5 py-1.5 text-[11px] font-mono-num hairline-border hover:bg-[var(--highlight-bg)] cursor-pointer"
              title="Invert monochrome palette"
            >
              {dark ? "LGT" : "DRK"}
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1 min-w-0">{children}</main>

      {/* Subtle footer with disclaimer and ? Shortcuts modal trigger */}
      <footer className="hairline-t mt-12 py-4 px-6">
        <div className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-3 text-[11px] font-mono-num muted-text">
          <span>
            {health
              ? `${health.snapshot_label} · LLM: ${health.llm_provider.toUpperCase()}${
                  health.llm_mocked ? " (MOCKED)" : ""
                } · Educational research only, never investment advice.`
              : "Educational research only · No buy/sell/target-price advice."}
          </span>
          <div className="flex items-center gap-4">
            <Link href="/red-flags" className="underline hover:text-[var(--fg)]">
              All Red Flags
            </Link>
            <Link href="/methodology" className="underline hover:text-[var(--fg)]">
              Methodology
            </Link>
            <button
              type="button"
              onClick={() => setShortcutsOpen(true)}
              className="underline hover:text-[var(--fg)] cursor-pointer"
            >
              ? Shortcuts
            </button>
          </div>
        </div>
      </footer>

      <ProofMetricsDrawer open={proofOpen} onClose={() => setProofOpen(false)} />
      <ShortcutsModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
    </div>
  );
}
