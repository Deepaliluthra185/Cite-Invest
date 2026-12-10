"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { API_BASE, HealthData } from "@/lib/api";

const NAV_ITEMS = [
  { href: "/", code: "HOME", label: "Home" },
  { href: "/tip", code: "TIP", label: "Check a Tip" },
  { href: "/company/ASSET_01", code: "REP", label: "Company Report" },
  { href: "/red-flags", code: "FLAG", label: "Red-Flag Scanner" },
  { href: "/portfolio", code: "PORT", label: "Portfolio & Risk" },
  { href: "/shock", code: "SHK", label: "Shock Replay" },
  { href: "/scorecard", code: "SCOR", label: "Scorecard" },
  { href: "/security-lab", code: "LAB", label: "Security Lab" },
  { href: "/methodology", code: "DATA", label: "Dataset & Methodology" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [dark, setDark] = useState(false);
  const [health, setHealth] = useState<HealthData | null>(null);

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
    <div className="min-h-screen flex bg-[var(--bg)] text-[var(--fg)]">
      {/* 56px Left Rail, text-only navigation */}
      <aside
        aria-label="Primary Navigation"
        className="w-14 shrink-0 hairline-r flex flex-col justify-between py-3 sticky top-0 h-screen bg-[var(--bg)]"
      >
        <div className="flex flex-col items-center gap-1">
          <Link
            href="/"
            className="text-[11px] font-mono-num font-semibold tracking-widest py-2 px-1 hairline-b w-full text-center"
            title="Cite & Invest Home"
          >
            C&amp;I
          </Link>
          <nav className="flex flex-col w-full mt-2">
            {NAV_ITEMS.map((item) => {
              const active =
                item.href === "/"
                  ? pathname === "/"
                  : pathname.startsWith(item.href.split("/").slice(0, 2).join("/"));
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  title={item.label}
                  className={`py-2.5 text-center text-[10px] font-mono-num tracking-wider transition-colors border-l-2 ${
                    active
                      ? "border-[var(--fg)] font-semibold text-[var(--fg)] bg-[var(--highlight-bg)]"
                      : "border-transparent muted-text hover:text-[var(--fg)]"
                  }`}
                >
                  {item.code}
                </Link>
              );
            })}
          </nav>
        </div>

        <button
          type="button"
          onClick={toggleTheme}
          aria-label="Toggle inverse dark mode"
          className="mx-1 py-1.5 text-[10px] font-mono-num hairline-border hover:bg-[var(--highlight-bg)] cursor-pointer"
          title="Invert monochrome palette"
        >
          {dark ? "LGT" : "DRK"}
        </button>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        {/* Minimal status bar */}
        <header className="h-10 px-4 hairline-b flex items-center justify-between text-[11px] font-mono-num">
          <div className="flex items-center gap-3 truncate">
            <Link href="/" className="font-semibold tracking-wider text-[var(--fg)]">
              CITE &amp; INVEST
            </Link>
            <span className="muted-text">/</span>
            <span className="muted-text truncate">
              {health
                ? `${health.snapshot_label} · LLM: ${health.llm_provider.toUpperCase()}${
                    health.llm_mocked ? " (MOCKED)" : ""
                  }`
                : "Connecting to engine…"}
            </span>
          </div>
          <div className="hidden md:flex items-center gap-4 muted-text">
            <span>EDUCATIONAL RESEARCH ONLY · NO ADVICE</span>
          </div>
        </header>

        <main className="flex-1 min-w-0">{children}</main>
      </div>
    </div>
  );
}
