"use client";

import React, {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { usePathname, useRouter } from "next/navigation";

export const TOUR_STORAGE_KEY = "cite_invest_tour_seen";

interface TourStep {
  target: string; // value of data-tour attribute
  title: string;
  body: string;
  route?: string; // navigate here before spotlighting
}

const TOUR_STEPS: TourStep[] = [
  {
    target: "thesis-verdict",
    route: "/",
    title: "Plain-English Research Thesis",
    body: "Start here. Our multi-agent desk reads regulatory filings and summarises whether the evidence supports a company—without hype or buy/sell advice.",
  },
  {
    target: "citation-pill",
    route: "/",
    title: "Click-to-Verify Filing Citations",
    body: "Every number is computed in Python and tied to an exact filing span. Click any [Filing ■] badge to inspect the highlighted PDF source.",
  },
  {
    target: "language-toggle",
    route: "/",
    title: "Instant Vernacular Translation",
    body: "Switch between English, Hindi, Punjabi, and Tamil. Explanations translate immediately while keeping every citation ID and financial number locked.",
  },
  {
    target: "tip-checker-nav",
    title: "Check a WhatsApp / Telegram Tip",
    body: "Got a forwarded stock rumour? Paste it here to quarantine prompt injections and verify every claim against Tier-1 regulatory filings.",
  },
  {
    target: "portfolio-shock-nav",
    title: "Rule-Based Risk & Shock Simulator",
    body: "Explore how deterministic Kelly sizing holds cash when evidence is thin—and test how the portfolio auto-de-risks during a simulated market shock.",
  },
];

interface Rect {
  top: number;
  left: number;
  width: number;
  height: number;
}

// Pad the DOMRect by `pad` pixels on all sides, clamped to the viewport.
function padRect(r: DOMRect, pad: number): Rect {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  return {
    top: Math.max(0, r.top - pad),
    left: Math.max(0, r.left - pad),
    width: Math.min(vw, r.width + pad * 2),
    height: Math.min(vh, r.height + pad * 2),
  };
}

// Selector used in querySelector for a data-tour value.
function sel(target: string): string {
  return `[data-tour="${target}"]`;
}

// Return the element only if it has non-zero layout dimensions.
function findVisible(target: string): HTMLElement | null {
  const el = document.querySelector<HTMLElement>(sel(target));
  if (!el) return null;
  const r = el.getBoundingClientRect();
  if (r.width === 0 && r.height === 0) return null;
  return el;
}

export function SpotlightTour({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const pathname = usePathname();
  const router = useRouter();

  // Portal target — only valid on the client.
  const [mounted, setMounted] = useState(false);
  useEffect(() => { setMounted(true); }, []);

  const [stepIdx, setStepIdx] = useState(0);
  const [rect, setRect] = useState<Rect | null>(null);
  // Tooltip card dimensions measured after render so we can clamp it.
  const cardRef = useRef<HTMLDivElement>(null);
  const [cardSize, setCardSize] = useState({ w: 360, h: 220 });

  // Abort controller for the polling loop so navigation/step-change tears it down cleanly.
  const abortRef = useRef<{ cancelled: boolean }>({ cancelled: false });
  // ResizeObserver watching the current target element.
  const roRef = useRef<ResizeObserver | null>(null);

  const step = TOUR_STEPS[stepIdx];

  // ── Finish / close ──────────────────────────────────────────────────────────
  const finishTour = useCallback(() => {
    try { localStorage.setItem(TOUR_STORAGE_KEY, "1"); } catch { /* ignore */ }
    setStepIdx(0);
    setRect(null);
    onClose();
  }, [onClose]);

  // ── Live rect sync (scroll / resize) ────────────────────────────────────────
  const syncRect = useCallback((target: string) => {
    const el = findVisible(target);
    if (!el) { setRect(null); return; }
    setRect(padRect(el.getBoundingClientRect(), 8));
  }, []);

  // ── Main effect: navigate → poll for element → scroll → lock rect ───────────
  useEffect(() => {
    if (!open || !step) return;

    // Tear down previous observers.
    abortRef.current.cancelled = true;
    abortRef.current = { cancelled: false };
    const abort = abortRef.current;

    roRef.current?.disconnect();
    roRef.current = null;
    setRect(null);

    // Navigate if needed.
    if (step.route && pathname !== step.route) {
      router.push(step.route);
      return; // The effect will re-run when pathname updates.
    }

    let pollMs = 0;
    const MAX_WAIT = 1500;
    const INTERVAL = 60;

    function attempt() {
      if (abort.cancelled) return;

      const el = findVisible(step.target);

      if (!el) {
        pollMs += INTERVAL;
        if (pollMs >= MAX_WAIT) {
          // Target never appeared — skip to next valid step.
          setStepIdx((i) => {
            const next = i + 1;
            return next < TOUR_STEPS.length ? next : i;
          });
          return;
        }
        setTimeout(attempt, INTERVAL);
        return;
      }

      // Element found and visible — scroll it into view first.
      el.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });

      // Sync rect immediately (pre-scroll position), then again after scroll settles.
      syncRect(step.target);

      // Re-sync after smooth scroll settles (~400 ms covers most scrolls).
      const t1 = setTimeout(() => { if (!abort.cancelled) syncRect(step.target); }, 160);
      const t2 = setTimeout(() => { if (!abort.cancelled) syncRect(step.target); }, 420);

      // Attach ResizeObserver to keep the cutout locked if the element resizes.
      const ro = new ResizeObserver(() => { if (!abort.cancelled) syncRect(step.target); });
      ro.observe(el);
      roRef.current = ro;

      return () => { clearTimeout(t1); clearTimeout(t2); };
    }

    attempt();

    return () => {
      abort.cancelled = true;
      roRef.current?.disconnect();
      roRef.current = null;
    };
  // pathname is intentionally in deps so the effect re-runs after navigation.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, stepIdx, pathname]);

  // ── Scroll / resize listeners ────────────────────────────────────────────────
  useEffect(() => {
    if (!open || !step) return;
    const handler = () => syncRect(step.target);
    window.addEventListener("resize", handler);
    window.addEventListener("scroll", handler, { capture: true, passive: true });
    return () => {
      window.removeEventListener("resize", handler);
      window.removeEventListener("scroll", handler, { capture: true });
    };
  }, [open, step, syncRect]);

  // ── Keyboard navigation ──────────────────────────────────────────────────────
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); finishTour(); }
      else if (e.key === "ArrowRight") {
        e.preventDefault();
        stepIdx >= TOUR_STEPS.length - 1 ? finishTour() : setStepIdx((i) => i + 1);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setStepIdx((i) => Math.max(0, i - 1));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, stepIdx, finishTour]);

  // ── Measure tooltip card after render ───────────────────────────────────────
  useEffect(() => {
    if (!cardRef.current) return;
    const { offsetWidth: w, offsetHeight: h } = cardRef.current;
    if (w > 0 && h > 0) setCardSize({ w, h });
  });

  if (!open || !mounted) return null;

  // ── Spotlight geometry ───────────────────────────────────────────────────────
  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;

  // Fallback centred rect when target hasn't been measured yet.
  const spotlight: Rect = rect ?? {
    top: Math.max(80, vh / 2 - 40),
    left: Math.max(24, vw / 2 - 140),
    width: Math.min(280, vw - 48),
    height: 80,
  };

  // Skip rendering a visibly broken 0×0 cutout.
  const hasValidRect = spotlight.width > 4 && spotlight.height > 4;

  const { top: sTop, left: sLeft, width: sW, height: sH } = spotlight;
  const sBottom = sTop + sH;
  const sRight = sLeft + sW;

  // ── Tooltip card placement ──────────────────────────────────────────────────
  const GAP = 14;
  const MARGIN = 16;
  const cardW = Math.min(360, vw - MARGIN * 2);
  const { h: cardH } = cardSize;

  // Vertical: prefer below, then above, then centred overlay.
  let cardTop: number;
  if (vh - sBottom >= cardH + GAP) {
    cardTop = sBottom + GAP;
  } else if (sTop >= cardH + GAP) {
    cardTop = sTop - cardH - GAP;
  } else {
    // Modal centre fallback — align card mid-viewport, shifted so it doesn't cover spotlight.
    cardTop = Math.min(vh - cardH - MARGIN, Math.max(MARGIN, sBottom + GAP));
  }
  cardTop = Math.max(MARGIN, Math.min(cardTop, vh - cardH - MARGIN));

  // Horizontal: centre under/over the spotlight, then clamp.
  let cardLeft = sLeft + sW / 2 - cardW / 2;
  cardLeft = Math.max(MARGIN, Math.min(cardLeft, vw - cardW - MARGIN));

  const easing = "all 300ms cubic-bezier(0.22, 1, 0.36, 1)";

  return createPortal(
    <div
      className="fixed inset-0"
      style={{ zIndex: 9900 }}
      role="dialog"
      aria-modal="true"
      aria-label={`Spotlight Tour Step ${stepIdx + 1} of ${TOUR_STEPS.length}`}
    >
      {/*
        SVG full-viewport mask:
        - White rectangle = fully opaque backdrop everywhere
        - Black rounded rect at the spotlight position = punches a transparent cutout
        The SVG sits behind the focus frame and tooltip (pointer-events: none on
        the cutout so the user can still interact with the highlighted element).
      */}
      {hasValidRect && (
        <svg
          aria-hidden="true"
          style={{
            position: "fixed",
            inset: 0,
            width: "100vw",
            height: "100vh",
            pointerEvents: "none",
            transition: easing,
          }}
        >
          <defs>
            <mask id="spotlight-mask">
              {/* White = visible (dimmed backdrop) */}
              <rect x="0" y="0" width="100%" height="100%" fill="white" />
              {/* Black = transparent cutout */}
              <rect
                x={sLeft}
                y={sTop}
                width={sW}
                height={sH}
                rx="3"
                ry="3"
                fill="black"
              />
            </mask>
          </defs>
          {/* Dimmed + blurred backdrop, masked out at spotlight */}
          <rect
            x="0"
            y="0"
            width="100%"
            height="100%"
            fill="rgba(10,10,10,0.72)"
            mask="url(#spotlight-mask)"
            style={{ backdropFilter: "blur(3px)" }}
          />
        </svg>
      )}

      {/* Four-pane backdrop (fallback + click-to-dismiss) — covers whole viewport */}
      {/* Top pane */}
      <div
        onClick={finishTour}
        style={{
          position: "fixed",
          top: 0,
          left: 0,
          right: 0,
          height: Math.max(0, sTop),
          background: hasValidRect ? "transparent" : "rgba(10,10,10,0.72)",
          backdropFilter: hasValidRect ? undefined : "blur(3px)",
          cursor: "default",
          transition: easing,
        }}
      />
      {/* Bottom pane */}
      <div
        onClick={finishTour}
        style={{
          position: "fixed",
          top: sBottom,
          left: 0,
          right: 0,
          bottom: 0,
          background: hasValidRect ? "transparent" : "rgba(10,10,10,0.72)",
          backdropFilter: hasValidRect ? undefined : "blur(3px)",
          cursor: "default",
          transition: easing,
        }}
      />
      {/* Left pane */}
      <div
        onClick={finishTour}
        style={{
          position: "fixed",
          top: sTop,
          left: 0,
          width: Math.max(0, sLeft),
          height: sH,
          background: hasValidRect ? "transparent" : "rgba(10,10,10,0.72)",
          backdropFilter: hasValidRect ? undefined : "blur(3px)",
          cursor: "default",
          transition: easing,
        }}
      />
      {/* Right pane */}
      <div
        onClick={finishTour}
        style={{
          position: "fixed",
          top: sTop,
          left: sRight,
          right: 0,
          height: sH,
          background: hasValidRect ? "transparent" : "rgba(10,10,10,0.72)",
          backdropFilter: hasValidRect ? undefined : "blur(3px)",
          cursor: "default",
          transition: easing,
        }}
      />

      {/* Crisp focus frame with pulse ring — no scale() transform */}
      {hasValidRect && (
        <div
          aria-hidden="true"
          style={{
            position: "fixed",
            top: sTop,
            left: sLeft,
            width: sW,
            height: sH,
            border: "2px solid #FFFFFF",
            borderRadius: "3px",
            pointerEvents: "none",
            boxShadow:
              "0 0 0 1px rgba(0,0,0,0.9), 0 0 0 5px rgba(255,255,255,0.18)",
            transition: easing,
            zIndex: 9910,
          }}
        />
      )}

      {/* Floating tooltip card — clamped inside viewport */}
      <div
        ref={cardRef}
        style={{
          position: "fixed",
          top: cardTop,
          left: cardLeft,
          width: cardW,
          zIndex: 9920,
          borderRadius: "2px",
          boxShadow: "4px 4px 0px var(--fg, #0a0a0a)",
          transition: easing,
        }}
        className="bg-[var(--bg)] text-[var(--fg)] border border-[var(--fg)] p-5 space-y-3"
      >
        {/* Header row */}
        <div className="flex items-center justify-between text-[11px] font-mono-num muted-text pb-2 hairline-b">
          <span>
            STEP {String(stepIdx + 1).padStart(2, "0")} /{" "}
            {String(TOUR_STEPS.length).padStart(2, "0")}
          </span>
          <button
            type="button"
            onClick={finishTour}
            className="underline hover:text-[var(--fg)] cursor-pointer"
          >
            Skip Tour
          </button>
        </div>

        <h3 className="font-serif-prose text-lg font-medium leading-snug">
          {step.title}
        </h3>
        <p className="text-xs leading-relaxed muted-text">{step.body}</p>

        {/* Step dots */}
        <div className="flex items-center gap-1.5 justify-center py-1">
          {TOUR_STEPS.map((_, i) => (
            <div
              key={i}
              style={{
                width: i === stepIdx ? 16 : 6,
                height: 6,
                borderRadius: 3,
                background:
                  i === stepIdx
                    ? "var(--fg)"
                    : "var(--border, rgba(0,0,0,0.2))",
                transition: "width 220ms ease, background 220ms ease",
              }}
            />
          ))}
        </div>

        {/* Navigation buttons */}
        <div className="flex items-center justify-between gap-2 font-mono-num text-xs">
          <button
            type="button"
            disabled={stepIdx === 0}
            onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
            className={`px-3 py-1.5 hairline-border ${
              stepIdx === 0
                ? "opacity-40 cursor-not-allowed"
                : "hover:bg-[var(--highlight-bg)] cursor-pointer"
            }`}
          >
            ← Back
          </button>
          <button
            type="button"
            onClick={() =>
              stepIdx >= TOUR_STEPS.length - 1 ? finishTour() : setStepIdx((i) => i + 1)
            }
            className="px-4 py-1.5 bg-[var(--fg)] text-[var(--bg)] font-semibold cursor-pointer"
          >
            {stepIdx >= TOUR_STEPS.length - 1 ? "Finish ■" : "Next →"}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
