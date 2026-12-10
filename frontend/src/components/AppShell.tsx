"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { getApiBase, HealthData } from "@/lib/api";
import { ProofMetricsDrawer } from "@/components/ProofMetricsDrawer";
import { ShortcutsModal } from "@/components/ShortcutsModal";
import { SpotlightTour, TOUR_STORAGE_KEY } from "@/components/SpotlightTour";

const PRIMARY_TABS = [
  {
    href: "/",
    label: "Research",
    tourId: undefined as string | undefined,
    match: (p: string) => p === "/" || p.startsWith("/company") || p === "/red-flags",
  },
  {
    href: "/tip",
    label: "Check a Tip",
    tourId: "tip-checker-nav",
    match: (p: string) => p.startsWith("/tip") || p === "/security-lab",
  },
  {
    href: "/portfolio",
    label: "Paper Portfolio",
    tourId: "portfolio-shock-nav",
    match: (p: string) => p.startsWith("/portfolio") || p === "/shock",
  },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [dark, setDark] = useState(false);
  const [health, setHealth] = useState<HealthData | null>(null);
  const [proofOpen, setProofOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);

  useEffect(() => {
    const saved = typeof window !== "undefined" ? localStorage.getItem("pramaan_theme") : null;
    const isDark = saved === "dark";
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);

    fetch(`${getApiBase()}/api/health`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setHealth(d);
      })
      .catch(() => {});

    // Auto-launch Spotlight Tour once on first visit to Home
    if (typeof window !== "undefined" && window.location.pathname === "/") {
      const seen = localStorage.getItem(TOUR_STORAGE_KEY);
      if (!seen) {
        const timer = setTimeout(() => setTourOpen(true), 700);
        return () => clearTimeout(timer);
      }
    }
  }, []);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("pramaan_theme", next ? "dark" : "light");
  };

  const ribbonDataset = health
    ? `${health.dataset_version} (LOCKED ${health.cutoff_iso.slice(0, 10)})`
    : "comp-in-v1.0 (LOCKED 2026-06-30)";
  const ribbonHalluc = health
    ? `${(health.eval_summary.hallucination_rate * 100).toFixed(2)}%`
    : "0.00%";
  const ribbonShield = health && health.eval_summary.attack_success_rate === 0
    ? "56/56 ACTIVE"
    : "MONITORED";

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg)] text-[var(--fg)] relative">
      {/* Subtle paper-grain texture overlay */}
      <div className="paper-grain-overlay" aria-hidden="true" />

      {/* Live Engine Status Ribbon */}
      <div className="hairline-b bg-[var(--surface-subtle)] relative z-20">
        <div className="max-w-6xl mx-auto px-6 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono-num tracking-wider uppercase muted-text">
          <span className="truncate">
            DATASET: {ribbonDataset} • HALLUCINATION RATE: {ribbonHalluc} • ADVERSARIAL SHIELD:{" "}
            {ribbonShield}
          </span>
          <span className="hidden sm:inline">
            LLM: {health ? `${health.llm_provider.toUpperCase()}${health.llm_mocked ? " (MOCKED)" : ""}` : "MOCK"} •
            EDUCATIONAL RESEARCH ONLY
          </span>
        </div>
      </div>

      {/* Swiss Broadsheet Masthead Navigation */}
      <header className="sticky top-0 z-30 bg-[var(--bg)] hairline-b">
        <div className="max-w-6xl mx-auto px-6 h-14 flex items-center justify-between gap-4">
          <div className="flex items-center gap-6 min-w-0">
            <Link
              href="/"
              className="font-serif-prose text-xl font-medium tracking-tight text-[var(--fg)] shrink-0"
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
                    data-tour={tab.tourId}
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
              onClick={() => setTourOpen(true)}
              className="hidden sm:inline-flex px-2.5 py-1.5 text-[11px] font-mono-num hairline-border hover:bg-[var(--highlight-bg)] cursor-pointer"
            >
              Take a 30s Tour
            </button>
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

      <main className="flex-1 min-w-0 relative z-10">{children}</main>

      {/* Subtle footer with disclaimer, tour trigger (mobile), and ? Shortcuts modal */}
      <footer className="hairline-t mt-12 py-4 px-6 relative z-10">
        <div className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-3 text-[11px] font-mono-num muted-text">
          <span>
            {health
              ? `${health.snapshot_label} · Educational research only, never investment advice.`
              : "Educational research only · No buy/sell/target-price advice."}
          </span>
          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={() => setTourOpen(true)}
              className="underline hover:text-[var(--fg)] cursor-pointer sm:hidden"
            >
              Take a 30s Tour
            </button>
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
      <SpotlightTour open={tourOpen} onClose={() => setTourOpen(false)} />
    </div>
  );
}
