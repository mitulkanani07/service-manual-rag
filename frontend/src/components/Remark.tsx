import type { ReactNode } from "react";

/** One important sentence between two lines, with its explanation. */
export function Remark({ title, alert, children }: { title: ReactNode; alert?: boolean; children: ReactNode }) {
  return (
    <div className="max-w-[41em] border-y-2 border-ink py-4" role={alert ? "alert" : undefined}>
      <b className="block">{title}</b>
      <p>{children}</p>
    </div>
  );
}
