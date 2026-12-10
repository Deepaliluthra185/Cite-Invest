"use client";

import React, { useEffect, useRef, useState } from "react";
import { DocumentRecord, getApiBase, TextSpan } from "@/lib/api";

export function PdfSpanViewer({
  documents,
  selectedSpan,
}: {
  documents: DocumentRecord[];
  selectedSpan: TextSpan | null;
}) {
  const [activeDocId, setActiveDocId] = useState<string>("");
  const [pageNum, setPageNum] = useState<number>(1);
  const [numPages, setNumPages] = useState<number>(1);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [pdfRendered, setPdfRendered] = useState<boolean>(false);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const spanRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (selectedSpan) {
      setActiveDocId(selectedSpan.doc_id);
      setPageNum(selectedSpan.page || 1);
      setTimeout(() => {
        spanRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 60);
    } else if (!activeDocId && documents.length > 0) {
      setActiveDocId(documents[documents.length - 1].doc_id);
    }
  }, [selectedSpan, documents, activeDocId]);

  const activeDoc =
    documents.find((d) => d.doc_id === activeDocId) ?? documents[documents.length - 1] ?? null;

  useEffect(() => {
    let cancelled = false;
    setPdfError(null);
    setPdfRendered(false);

    if (!activeDoc || !activeDoc.pdf_rel_path || !canvasRef.current) {
      return;
    }

    const renderPdf = async () => {
      try {
        const pdfjsLib = await import("pdfjs-dist/legacy/build/pdf.mjs");
        // Disable external worker requirement if CDN unavailable; pdfjs legacy runs inline fallback smoothly.
        pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
          "pdfjs-dist/legacy/build/pdf.worker.min.mjs",
          import.meta.url
        ).toString();

        const url = `${getApiBase()}/api/documents/${encodeURIComponent(activeDoc.doc_id)}/pdf`;
        const loadingTask = pdfjsLib.getDocument(url);
        const pdf = await loadingTask.promise;
        if (cancelled) return;
        setNumPages(pdf.numPages);
        const safePage = Math.min(Math.max(1, pageNum), pdf.numPages);
        const page = await pdf.getPage(safePage);
        if (cancelled || !canvasRef.current) return;

        const viewport = page.getViewport({ scale: 1.15 });
        const canvas = canvasRef.current;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;

        canvas.height = viewport.height;
        canvas.width = viewport.width;
        await page.render({ canvasContext: ctx, viewport }).promise;
        if (!cancelled) setPdfRendered(true);
      } catch (err) {
        if (!cancelled) {
          setPdfError(err instanceof Error ? err.message : "PDF render fallback to text span");
        }
      }
    };

    renderPdf();
    return () => {
      cancelled = true;
    };
  }, [activeDoc, pageNum]);

  if (!activeDoc) {
    return (
      <div className="p-4 text-xs muted-text font-mono-num">
        No source documents visible for this asset at cutoff.
      </div>
    );
  }

  const raw = activeDoc.raw_text;
  const matchSpan = selectedSpan && selectedSpan.doc_id === activeDoc.doc_id ? selectedSpan : null;
  const before = matchSpan ? raw.slice(0, matchSpan.char_start) : raw;
  const highlighted = matchSpan ? raw.slice(matchSpan.char_start, matchSpan.char_end) : "";
  const after = matchSpan ? raw.slice(matchSpan.char_end) : "";

  return (
    <div className="h-full flex flex-col">
      <div className="px-3 py-2 hairline-b flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono-num bg-[var(--surface-subtle)]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="muted-text">SOURCE:</span>
          <select
            aria-label="Select source document"
            value={activeDoc.doc_id}
            onChange={(e) => {
              setActiveDocId(e.target.value);
              setPageNum(1);
            }}
            className="hairline-border bg-[var(--bg)] text-[var(--fg)] px-1.5 py-0.5 text-[11px] max-w-[260px] truncate"
          >
            {documents.map((d) => (
              <option key={d.doc_id} value={d.doc_id}>
                {d.doc_id} (Tier {d.trust_tier})
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2 muted-text">
          <span>TIER {activeDoc.trust_tier}</span>
          <span>·</span>
          <span>{activeDoc.published_at.slice(0, 10)}</span>
          {activeDoc.pdf_rel_path && (
            <>
              <span>·</span>
              <button
                type="button"
                onClick={() => setPageNum((p) => Math.max(1, p - 1))}
                className="hairline-border px-1.5 py-0.5 hover:bg-[var(--highlight-bg)] cursor-pointer"
              >
                Prev
              </button>
              <span>
                p.{pageNum}/{numPages}
              </span>
              <button
                type="button"
                onClick={() => setPageNum((p) => Math.min(numPages, p + 1))}
                className="hairline-border px-1.5 py-0.5 hover:bg-[var(--highlight-bg)] cursor-pointer"
              >
                Next
              </button>
            </>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-4">
        {/* Highlighted exact span text / cell ref */}
        <div className="hairline-border p-3 bg-[var(--bg)]">
          <div className="flex items-center justify-between text-[10px] font-mono-num muted-text mb-2 pb-1 hairline-b">
            <span>
              EXACT OFFSET EXTRACTION {matchSpan ? `· ${matchSpan.span_id}` : ""}
            </span>
            <span>
              {matchSpan
                ? `p.${matchSpan.page} [${matchSpan.char_start}:${matchSpan.char_end}] ${
                    matchSpan.cell_ref ?? ""
                  }`
                : "Click any [SPAN] footnote on the left to highlight"}
            </span>
          </div>
          <pre className="whitespace-pre-wrap text-xs font-mono-num leading-relaxed m-0">
            {before}
            {matchSpan && (
              <mark
                ref={spanRef as unknown as React.RefObject<HTMLElement>}
                className="bg-[var(--fg)] text-[var(--bg)] px-1 py-0.5 font-semibold"
              >
                {highlighted}
              </mark>
            )}
            {after}
          </pre>
        </div>

        {/* Rendered PDF page canvas via pdf.js when PDF binary exists */}
        {activeDoc.pdf_rel_path && (
          <div className="hairline-border p-2 bg-[#ffffff]">
            <div className="text-[10px] font-mono-num text-[#6b6b6b] pb-1 mb-2 border-b border-[#e5e5e5] flex justify-between">
              <span>PDF PAGE VIEW (pdf.js) — {activeDoc.pdf_rel_path}</span>
              <a
                href={`${getApiBase()}/api/documents/${encodeURIComponent(activeDoc.doc_id)}/pdf`}
                target="_blank"
                rel="noreferrer"
                className="underline text-[#0a0a0a]"
              >
                Open raw PDF
              </a>
            </div>
            {pdfError && (
              <div className="text-[11px] font-mono-num text-[#6b6b6b] p-2">
                PDF canvas unavailable ({pdfError}); offset text extraction shown above.
              </div>
            )}
            <canvas
              ref={canvasRef}
              className={`max-w-full h-auto block ${pdfRendered ? "" : "hidden"}`}
            />
          </div>
        )}
      </div>
    </div>
  );
}
