"use client";

import React from "react";

export function StatusMark({
  status,
  text,
  verdictStamp = false,
}: {
  status: "Supported" | "Contradicted" | "Unverifiable" | string;
  text?: string;
  verdictStamp?: boolean;
}) {
  const rotClass = verdictStamp ? "ink-stamp-verdict" : "";

  if (status === "Supported") {
    return (
      <span className={`ink-stamp ${rotClass}`}>
        <span aria-hidden="true">■</span>
        <span>{text ?? "Supported"}</span>
      </span>
    );
  }
  if (status === "Contradicted") {
    return (
      <span className={`ink-stamp ink-stamp-danger ${rotClass}`}>
        <span aria-hidden="true">✕</span>
        <span className="line-through">{text ?? "Contradicted"}</span>
      </span>
    );
  }
  return (
    <span className={`ink-stamp ink-stamp-muted ${rotClass}`}>
      <span aria-hidden="true">□</span>
      <span>{text ?? "Unverifiable"}</span>
    </span>
  );
}
