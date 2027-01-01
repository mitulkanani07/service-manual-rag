"use client";

import { type KeyboardEvent, type RefObject, useEffect, useMemo, useRef, useState } from "react";
import type { Airplane, Notice } from "@/lib/api";
import { paintOf } from "@/lib/paint";
import { marksOf, markOf, placeLabels } from "@/lib/places";
import { useSpace } from "@/lib/useSpace";
import { PlaneDrawing } from "./PlaneDrawing";

type Props = {
  airplane: Airplane;
  notices: Notice[];
  open: string | null;
  onOpen: (code: string) => void;
  /** A newly chosen airplane rolls in, one time. */
  rolling: boolean;
  onStopped: () => void;
};

/** The part of the drawing that is visible. On a wide screen the title stands above the nose, so
 * it needs more sky. Left, top, width, height in the units of the drawing. */
const WIDE = [-60, -20, 1660, 791] as const;
const NARROW = [0, 110, 1600, 661] as const;

export function PlaneView(props: Props) {
  const { airplane, notices, open, onOpen, rolling, onStopped } = props;
  const svg = useRef<SVGSVGElement>(null);
  const { width, left } = useSpace(svg);
  const measure = useTextWidth(svg);
  // Until the width is known, the drawing uses the wide view.
  const [view, setView] = useState<readonly number[]>(WIDE);
  useEffect(() => {
    const wide = matchMedia("(min-width: 1241px)");
    const update = () => setView(wide.matches ? WIDE : NARROW);
    update();
    wide.addEventListener("change", update);
    return () => wide.removeEventListener("change", update);
  }, []);

  // The text of a label is 17 pixels high on every screen.
  const pixels = (width || view[2]) / view[2];
  const size = Math.min(38, Math.max(19, 17 / pixels));
  // On a phone the drawing is wider than the screen and starts left of it.
  const leftEdge = view[0] + (10 - left) / pixels;
  const labels = width && measure ? placeLabels(notices, size, leftEdge, (t) => measure(t, size)) : [];

  const key = (code: string) => (event: KeyboardEvent) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    onOpen(code);
  };

  return (
    <svg
      ref={svg}
      className={`relative block h-auto w-full max-desktop:col-span-full max-desktop:mt-2.5 max-phone:mt-1.5 max-phone:ml-[-3%] max-phone:w-[200%] ${rolling ? "motion-safe:animate-taxi" : ""}`}
      onAnimationEnd={onStopped}
      viewBox={view.join(" ")}
      role="group"
      aria-label="Drawing of the airplane. The labels show the rough place of each part that has a rule."
    >
      <PlaneDrawing serial={airplane.serial} paint={paintOf(airplane.serial)} marks={marksOf(notices)} />
      {labels.map(({ notice, name, x, y, width, height, line }) => {
        const maybe = markOf(notice) === "maybe";
        const look = maybe
          ? "fill-paper stroke-ink [stroke-dasharray:7_5] group-focus-visible:[stroke-dasharray:none]"
          : "fill-must stroke-paper group-focus-visible:stroke-ink";
        const edge = open === notice.doc_code ? "stroke-7" : "stroke-3 group-hover:stroke-7";
        return (
          <g
            key={notice.doc_code}
            className="group cursor-pointer focus-visible:outline-none"
            role="button"
            tabIndex={0}
            aria-label={`${name}: show the rule`}
            onClick={() => onOpen(notice.doc_code)}
            onKeyDown={key(notice.doc_code)}
          >
            <line className="stroke-paper stroke-[3.5]" {...line} />
            <rect
              className={`${look} ${edge} group-focus-visible:stroke-8`}
              rx="5"
              x={x}
              y={y}
              width={width}
              height={height}
            />
            <text
              className={`font-bold ${maybe ? "fill-ink" : "fill-paper"}`}
              x={x + size * 0.65}
              y={y + height * 0.67}
              fontSize={size}
            >
              {name}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/** Measures text in the font of the element. null until the font is loaded. */
function useTextWidth(ref: RefObject<Element | null>) {
  const [font, setFont] = useState("");
  useEffect(() => {
    let left = false;
    void document.fonts.ready.then(() => {
      if (!left && ref.current) setFont(getComputedStyle(ref.current).fontFamily);
    });
    return () => void (left = true);
  }, [ref]);

  return useMemo(() => {
    const pen = font ? document.createElement("canvas").getContext("2d") : null;
    if (!pen) return null;
    return (text: string, size: number) => {
      pen.font = `700 ${size}px ${font}`;
      return pen.measureText(text).width;
    };
  }, [font]);
}
