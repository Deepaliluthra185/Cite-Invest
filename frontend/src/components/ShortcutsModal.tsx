"use client";

import React, { useEffect } from "react";

export function ShortcutsModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const keys = [
    { key: "/", desc: "Focus search / filter input" },
    { key: "j / k", desc: "Move selection down / up in lists" },
    { key: "g", desc: "Jump to top item" },
    { key: "Enter", desc: "Open selected asset report" },
    { key: "Esc", desc: "Close active drawer or modal" },
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Keyboard Shortcuts"
    >
      <div className="w-full max-w-sm bg-[var(--bg)] text-[var(--fg)] hairline-border p-5 space-y-4">
        <div className="flex items-center justify-between hairline-b pb-2">
          <h2 className="font-serif-prose text-base font-medium">Keyboard Shortcuts</h2>
          <button
            type="button"
            onClick={onClose}
            className="text-xs font-mono-num hairline-border px-2 py-0.5 cursor-pointer"
          >
            Esc
          </button>
        </div>
        <div className="space-y-2 text-xs">
          {keys.map((item) => (
            <div key={item.key} className="flex items-center justify-between">
              <span className="muted-text">{item.desc}</span>
              <kbd className="font-mono-num hairline-border px-1.5 py-0.5 text-[11px]">
                {item.key}
              </kbd>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
