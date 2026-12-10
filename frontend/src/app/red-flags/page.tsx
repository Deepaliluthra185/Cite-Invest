"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { apiGet, RedFlagItem } from "@/lib/api";

export default function RedFlagsPage() {
  const [flags, setFlags] = useState<RedFlagItem[]>([]);
  const [filter, setFilter] = useState("");
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [loading, setLoading] = useState(true);
  const searchRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    apiGet<RedFlagItem[]>("/api/red-flags")
      .then((res) => {
        setFlags(res);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, []);

  const filtered = flags.filter((f) => {
    const q = filter.trim().toLowerCase();
    if (!q) return true;
    return (
      f.asset_id.toLowerCase().includes(q) ||
      f.category.toLowerCase().includes(q) ||
      f.detail.toLowerCase().includes(q)
    );
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.activeElement === searchRef.current) return;
      if (e.key === "/") {
        e.preventDefault();
        searchRef.current?.focus();
      } else if (e.key === "j") {
        setSelectedIdx((i) => Math.min(Math.max(0, filtered.length - 1), i + 1));
      } else if (e.key === "k") {
        setSelectedIdx((i) => Math.max(0, i - 1));
      } else if (e.key === "g") {
        setSelectedIdx(0);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [filtered.length]);

  return (
    <div className="max-w-6xl mx-auto px-6 py-8 space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 hairline-b pb-3">
        <div>
          <h1 className="font-serif-prose text-2xl font-medium">Red-Flag Scanner</h1>
          <p className="text-xs muted-text mt-1">
            Promoter pledging, auditor resignations, related-party loans, CFO vs. PAT divergence,
            and regulatory disclosures.
          </p>
        </div>
        <input
          ref={searchRef}
          type="text"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value);
            setSelectedIdx(0);
          }}
          placeholder="Filter (/ to focus)…"
          className="hairline-border bg-[var(--bg)] px-2.5 py-1.5 text-xs font-mono-num w-56"
        />
      </div>

      {loading ? (
        <div className="h-32 hairline-border bg-[var(--surface-subtle)]" />
      ) : (
        <div className="hairline-border overflow-x-auto">
          <table className="terminal-table">
            <thead>
              <tr>
                <th>Severity</th>
                <th>Asset</th>
                <th>Category</th>
                <th>Finding & Source Evidence</th>
                <th>Span</th>
                <th>Published</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((rf, idx) => (
                <tr key={rf.flag_id} data-selected={idx === selectedIdx}>
                  <td
                    className={`font-mono-num uppercase font-semibold ${
                      rf.severity === "critical" || rf.severity === "high" ? "danger-text" : ""
                    }`}
                  >
                    {rf.severity}
                  </td>
                  <td className="font-mono-num font-semibold">
                    <Link href={`/company/${rf.asset_id}`} className="underline">
                      {rf.asset_id}
                    </Link>
                  </td>
                  <td className="font-mono-num text-xs">{rf.category}</td>
                  <td className="text-xs font-serif-prose max-w-md">{rf.detail}</td>
                  <td className="font-mono-num text-[11px]">
                    <Link href={`/company/${rf.asset_id}`} className="underline">
                      {rf.span_id}
                    </Link>
                  </td>
                  <td className="font-mono-num text-[11px] muted-text">
                    {rf.published_at.slice(0, 10)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
