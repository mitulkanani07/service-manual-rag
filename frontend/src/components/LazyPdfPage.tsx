"use client";

import dynamic from "next/dynamic";

/** The PDF code is large and needs a browser, so it loads only when a page is shown. */
export const LazyPdfPage = dynamic(() => import("./PdfPage"), {
  ssr: false,
  loading: () => <p className="note">Loading the original page</p>,
});
