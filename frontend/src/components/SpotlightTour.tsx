"use client";

import React, { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

export const TOUR_STORAGE_KEY = "cite_invest_tour_seen";

interface TourStep {
  selector: string;
  title: string;
  body: string;
  route?: string;
}

const TOUR_STEPS: TourStep[] = [
  {
    selector: '[data-tour="thesis-verdict"]',
    route: "/",
    title: "Plain-English Research Thesis",
    body: "Start here. Our multi-agent desk reads regulatory filings and summarizes whether the evidence supports a company—without hype or buy/sell advice.",
  },
  {
    selector: '[data-tour="citation-pill"]',
    route: "/",
    title: "Click-to-Verify Filing Citations",
    body: "Every number is computed in Python and tied to an exact filing span. Click any [Filing ■] badge to inspect the highlighted PDF source.",
  },
  {
    selector: '[data-tour="language-toggle"]',
    route: "/",
    title: "Instant Vernacular Translation",
    body: "Switch between English, Hindi, Punjabi, and Tamil. Explanations translate immediately while keeping every citation ID and financial number locked.",
  },
  {
    selector: '[data-tour="tip-checker-nav"]',
    title: "Check a WhatsApp / Telegram Tip",
    body: "Got a forwarded stock rumor? Paste it here to quarantine prompt injections and verify every claim against Tier-1 regulatory filings.",
  },
  {
    selector: '[data-tour="portfolio-shock-nav"]',
    title: "Rule-Based Risk & Shock Simulator",
    body: "Explore how deterministic Kelly sizing holds cash when evidence is thin—and test how the portfolio auto-de-risks during a simulated market shock.",
  },
];

interface BoxRect {
  top: number;
  left: number;
  width: number;
  height: number;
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
  const [stepIdx, setStepIdx] = useState(0);
  const [targetRect, setTargetRect] = useState<BoxRect | null>(null);
  const [viewport, setViewport] = useState({
    w: typeof window !== "undefined" ? window.innerWidth : 1280,
    h: typeof window !== "undefined" ? window.innerHeight : 800,
  });

  const step = TOUR_STEPS[stepIdx];

  const finishTour = useCallback(() => {
    try {
      localStorage.setItem(TOUR_STORAGE_KEY, "1");
    } catch {
      // Ignore storage errors
    }
    setStepIdx(0);
    onClose();
  }, [onClose]);

  const measureTarget = useCallback(() => {
    if (!open || !step) return;
    setViewport({ w: window.innerWidth, h: window.innerHeight });
    const el = document.querySelector(step.selector) as HTMLElement | null;
    if (!el) {
      setTargetRect(null);
      return;
    }
    const r = el.getBoundingClientRect();
    const pad = 6;
    setTargetRect({
      top: Math.max(4, r.top - pad),
      left: Math.max(4, r.left - pad),
      width: Math.min(window.innerWidth - 8, r.width + pad * 2),
      height: Math.min(window.innerHeight - 8, r.height + pad * 2),
    });
  }, [open, step]);

  // Navigate to step route if needed and scroll target into view
  useEffect(() => {
    if (!open || !step) return;
    setViewport({ w: window.innerWidth, h: window.innerHeight });
    if (step.route && pathname !== step.route) {
      router.push(step.route);
      return;
    }

    let cancelled = false;
    let attempts = 0;

    const tryFindAndScroll = () => {
      if (cancelled) return;
      const el = document.querySelector(step.selector) as HTMLElement | null;
      if (el) {
        measureTarget();
        const r = el.getBoundingClientRect();
        const inView = r.top >= 64 && r.bottom <= window.innerHeight - 40;
        if (!inView) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
        }
        setTimeout(() => {
          if (!cancelled) measureTarget();
        }, 120);
        return;
      }
      attempts += 1;
      if (attempts < 25) {
        setTimeout(tryFindAndScroll, 120);
      } else {
        setTargetRect(null);
      }
    };

    tryFindAndScroll();
    return () => {
      cancelled = true;
    };
  }, [open, step, pathname, router, measureTarget]);

  useEffect(() => {
    if (!open) return;
    const onResizeOrScroll = () => measureTarget();
    window.addEventListener("resize", onResizeOrScroll);
    window.addEventListener("scroll", onResizeOrScroll, true);
    return () => {
      window.removeEventListener("resize", onResizeOrScroll);
      window.removeEventListener("scroll", onResizeOrScroll, true);
    };
  }, [open, measureTarget]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        finishTour();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        if (stepIdx >= TOUR_STEPS.length - 1) {
          finishTour();
        } else {
          setStepIdx((i) => i + 1);
        }
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setStepIdx((i) => Math.max(0, i - 1));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, stepIdx, finishTour]);

  if (!open || !step) return null;

  const rect: BoxRect = targetRect ?? {
    top: Math.max(80, viewport.h / 2 - 40),
    left: Math.max(24, viewport.w / 2 - 140),
    width: 280,
    height: 80,
  };

  // Compute auto-flipping floating tooltip card coordinates so it never clips off-screen.
  const cardW = Math.min(360, viewport.w - 32);
  const estCardH = 215;
  const gap = 14;
  const spaceBelow = viewport.h - (rect.top + rect.height);
  const spaceAbove = rect.top;

  let cardTop: number;
  if (spaceBelow >= estCardH + gap) {
    cardTop = rect.top + rect.height + gap;
  } else if (spaceAbove >= estCardH + gap) {
    cardTop = Math.max(16, rect.top - estCardH - gap);
  } else {
    cardTop = Math.min(viewport.h - estCardH - 16, Math.max(16, rect.top + 16));
  }

  let cardLeft = rect.left;
  if (cardLeft + cardW > viewport.w - 16) {
    cardLeft = viewport.w - cardW - 16;
  }
  if (cardLeft < 16) {
    cardLeft = 16;
  }

  const transitionStyle = "all 320ms cubic-bezier(0.22, 1, 0.36, 1)";
  const rightEdge = rect.left + rect.width;
  const bottomEdge = rect.top + rect.height;

  return (
    <div
      className="fixed inset-0 z-50"
      role="dialog"
      aria-modal="true"
      aria-label={`Spotlight Tour Step ${stepIdx + 1} of ${TOUR_STEPS.length}`}
    >
      {/* 4 blurred + dimmed backdrop panes leaving the spotlight cutout crisp & interactive */}
      <div
        onClick={finishTour}
        style={{
          position: "fixed",
          top: 0,
          left: 0,
          right: 0,
          height: Math.max(0, rect.top),
          background: "rgba(10, 10, 10, 0.72)",
          backdropFilter: "blur(3px)",
          transition: transitionStyle,
        }}
      />
      <div
        onClick={finishTour}
        style={{
          position: "fixed",
          top: bottomEdge,
          left: 0,
          right: 0,
          bottom: 0,
          background: "rgba(10, 10, 10, 0.72)",
          backdropFilter: "blur(3px)",
          transition: transitionStyle,
        }}
      />
      <div
        onClick={finishTour}
        style={{
          position: "fixed",
          top: rect.top,
          left: 0,
          width: Math.max(0, rect.left),
          height: rect.height,
          background: "rgba(10, 10, 10, 0.72)",
          backdropFilter: "blur(3px)",
          transition: transitionStyle,
        }}
      />
      <div
        onClick={finishTour}
        style={{
          position: "fixed",
          top: rect.top,
          left: rightEdge,
          right: 0,
          height: rect.height,
          background: "rgba(10, 10, 10, 0.72)",
          backdropFilter: "blur(3px)",
          transition: transitionStyle,
        }}
      />

      {/* Sharp 1.5px high-contrast spotlight frame */}
      <div
        aria-hidden="true"
        style={{
          position: "fixed",
          top: rect.top,
          left: rect.left,
          width: rect.width,
          height: rect.height,
          border: "1.5px solid #FFFFFF",
          borderRadius: "2px",
          pointerEvents: "none",
          boxShadow: "0 0 0 1px #0A0A0A",
          transition: transitionStyle,
        }}
      />

      {/* Floating Editorial Tooltip Card */}
      <div
        style={{
          position: "fixed",
          top: cardTop,
          left: cardLeft,
          width: cardW,
          borderRadius: "2px",
          boxShadow: "4px 4px 0px var(--fg)",
          transition: transitionStyle,
        }}
        className="bg-[var(--bg)] text-[var(--fg)] border border-[var(--fg)] p-5 space-y-3 z-50"
      >
        <div className="flex items-center justify-between text-[11px] font-mono-num muted-text pb-2 hairline-b">
          <span>
            STEP {String(stepIdx + 1).padStart(2, "0")} / {String(TOUR_STEPS.length).padStart(2, "0")}
          </span>
          <button
            type="button"
            onClick={finishTour}
            className="underline hover:text-[var(--fg)] cursor-pointer"
          >
            Skip Tour
          </button>
        </div>

        <h3 className="font-serif-prose text-lg font-medium leading-snug">{step.title}</h3>
        <p className="text-xs leading-relaxed muted-text">{step.body}</p>

        <div className="pt-2 flex items-center justify-between gap-2 font-mono-num text-xs">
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
            Back
          </button>
          <button
            type="button"
            onClick={() => {
              if (stepIdx >= TOUR_STEPS.length - 1) {
                finishTour();
              } else {
                setStepIdx((i) => i + 1);
              }
            }}
            className="px-4 py-1.5 bg-[var(--fg)] text-[var(--bg)] font-semibold cursor-pointer"
          >
            {stepIdx >= TOUR_STEPS.length - 1 ? "Finish ■" : "Next →"}
          </button>
        </div>
      </div>
    </div>
  );
}
