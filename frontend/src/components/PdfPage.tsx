"use client";

import { useMemo, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import { type Box, fileUrl, type Role, roleHeader } from "@/lib/api";
import { isInside, numbersIn } from "@/lib/boxes";

// react-pdf wants this line in the same file as <Document>.
pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();
// The drawings in the notices are JBIG2 pictures. Without this decoder they stay empty.
const OPTIONS = { wasmUrl: "/pdfjs/" };

type Props = {
  documentId: number;
  role: Role;
  page: number;
  /** Screen pixels for one PDF point. */
  scale: number;
  /** These places stay white. The rest of the page gets the color of the desk. */
  boxes?: Box[];
  /** Mark these numbers inside the boxes. */
  numbers?: string[];
  /** Runs when the text is on the screen. Gives the box to show first and a number inside it. */
  onReady?: (box: Box | undefined, mark: Box | undefined) => void;
};

/** One page of the original PDF. Needs a browser, so load it with ssr: false. */
export default function PdfPage(props: Props) {
  const { documentId, role, page, scale, boxes = [], numbers = [], onReady } = props;
  const paper = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<[number, number] | null>(null);
  const [marks, setMarks] = useState<Box[]>([]);
  // A new object would load the file again.
  const file = useMemo(
    () => ({ url: fileUrl(documentId), httpHeaders: roleHeader(role) }),
    [documentId, role],
  );

  const findMarks = () => {
    const found = paper.current ? markNumbers(paper.current, scale, boxes, numbers) : [];
    const inside = (box: Box) => found.find((mark) => isInside(mark, box));
    const box = boxes.find(inside) ?? boxes[0];
    setMarks(found);
    onReady?.(box, box && inside(box));
  };
  const first = boxes.findIndex((box) => marks.some((mark) => isInside(mark, box)));

  return (
    <div className="page" ref={paper}>
      <Document
        file={file}
        options={OPTIONS}
        suspense={false}
        loading={<p className="note">Loading the original page</p>}
        error={<p className="note">The original page could not be loaded. Is the backend running?</p>}
      >
        <Page
          pageNumber={page}
          scale={scale}
          suspense={false}
          loading={<p className="note">Loading the original page</p>}
          error={<p className="note">This page could not be shown.</p>}
          renderAnnotationLayer={false}
          onLoadSuccess={({ originalWidth, originalHeight }) =>
            setSize([originalWidth, originalHeight])
          }
          onRenderTextLayerSuccess={findMarks}
        />
      </Document>
      {size && boxes.length > 0 && (
        <svg viewBox={`0 0 ${size[0]} ${size[1]}`} aria-hidden="true">
          <path className="shade" fillRule="evenodd" d={around(size, boxes)} />
          {marks.map((mark) => (
            <rect key={mark.join()} className="number" {...rectOf(mark, 0.8)} />
          ))}
          {boxes.map((box, i) => (
            <rect key={box.join()} className={i === Math.max(0, first) ? "box first" : "box"} {...rectOf(box, 3)} />
          ))}
        </svg>
      )}
    </div>
  );
}

const rectOf = ([left, top, right, bottom]: Box, space: number) => ({
  x: left - space,
  y: top - space,
  width: right - left + 2 * space,
  height: bottom - top + 2 * space,
});

/** The whole page with a hole for every box. */
function around([width, height]: [number, number], boxes: Box[]) {
  const holes = boxes.map((box) => {
    const { x, y, width: w, height: h } = rectOf(box, 3);
    return `M${x} ${y}h${w}v${h}h${-w}Z`;
  });
  return `M0 0H${width}V${height}H0Z${holes.join("")}`;
}

/** react-pdf puts invisible text on top of the picture of the page. The browser knows where each
 * letter of it is. */
function markNumbers(paper: HTMLElement, scale: number, boxes: Box[], wanted: string[]): Box[] {
  const start = paper.getBoundingClientRect();
  const marks: Box[] = [];
  for (const span of paper.querySelectorAll(".textLayer span")) {
    const text = span.firstChild;
    if (!(text instanceof Text)) continue;
    for (const { value, start: from } of numbersIn(text.data)) {
      if (!wanted.includes(value)) continue;
      const range = new Range();
      range.setStart(text, from);
      range.setEnd(text, from + value.length);
      const place = range.getBoundingClientRect();
      const mark: Box = [
        (place.left - start.left) / scale,
        (place.top - start.top) / scale,
        (place.right - start.left) / scale,
        (place.bottom - start.top) / scale,
      ];
      if (boxes.some((box) => isInside(mark, box))) marks.push(mark);
    }
  }
  return marks;
}
