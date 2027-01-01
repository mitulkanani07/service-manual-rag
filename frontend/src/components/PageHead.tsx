import type { ReactNode } from "react";

const GREEN = "-mt-px bg-field px-pad pt-6.5 pb-2";

type Props = {
  title: ReactNode;
  /** A link back, above the title. */
  above?: ReactNode;
  role?: "alert" | "status";
  children?: ReactNode;
};

/** The green top of a page: the answer as a title, then one short text. */
export function PageHead({ title, above, role, children }: Props) {
  return (
    <section className={GREEN} role={role}>
      {above}
      <h1 className="max-w-[20em]">{title}</h1>
      {children && <p className="mt-3 max-w-[44em] text-xl">{children}</p>}
    </section>
  );
}

export function PageLoading({ children }: { children: ReactNode }) {
  return (
    <p className={GREEN} role="status">
      {children}
    </p>
  );
}
