"use client";

import type { MouseEvent, ReactNode } from "react";
import { call, fileUrl, type Role } from "@/lib/api";

type Props = {
  documentId: number;
  page?: number;
  role: Role;
  /** Only a manager may read this file. */
  secret?: boolean;
  className?: string;
  children: ReactNode;
};

/** Opens the original PDF in a new tab. */
export function PdfLink({ documentId, page, role, secret, className, children }: Props) {
  // A normal link cannot send the role, so a file for managers is loaded first.
  const openSecret = async (event: MouseEvent) => {
    event.preventDefault();
    const tab = window.open("", "_blank");
    try {
      const file = await (await call(`/api/documents/${documentId}/file`, role)).blob();
      if (tab) tab.location.href = URL.createObjectURL(file);
    } catch {
      tab?.close();
    }
  };
  return (
    <a
      className={className}
      href={fileUrl(documentId, page)}
      target="_blank"
      rel="noopener"
      onClick={secret ? openSecret : undefined}
    >
      {children}
    </a>
  );
}
