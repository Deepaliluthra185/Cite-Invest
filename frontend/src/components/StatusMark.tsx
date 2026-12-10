"use client";

import React from "react";

export function StatusMark({
  status,
  text,
}: {
  status: "Supported" | "Contradicted" | "Unverifiable" | string;
  text?: string;
}) {
  if (status === "Supported") {
    return (
      <span className="inline-flex items-center gap-1.5 font-mono-num text-xs">
        <span aria-hidden="true">■</span>
        <span>{text ?? "Supported"}</span>
      </span>
    );
  }
  if (status === "Contradicted") {
    return (
      <span className="inline-flex items-center gap-1.5 font-mono-num text-xs danger-text">
        <span aria-hidden="true">✕</span>
        <span className="line-through">{text ?? "Contradicted"}</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 font-mono-num text-xs muted-text">
      <span aria-hidden="true">□</span>
      <span>{text ?? "Unverifiable"}</span>
    </span>
  );
}
