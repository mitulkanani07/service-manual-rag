import type { ComponentProps, FormEvent } from "react";

type Props = Omit<ComponentProps<"input">, "onSubmit"> & {
  id: string;
  label: string;
  /** Stays at the bottom of the window. */
  docked?: boolean;
  busy?: boolean;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
};

/** The dark bar with the question field. All other props go to the field. */
export function AskBar({ id, label, docked, busy, onSubmit, ...field }: Props) {
  return (
    <form
      className={`grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-5.5 gap-y-2.5 bg-ink px-pad py-4 text-paper max-phone:grid-cols-[minmax(0,1fr)_auto] ${docked ? "sticky bottom-0 z-5 max-phone:py-2.5" : ""}`}
      data-proof={docked ? "bar" : undefined}
      onSubmit={onSubmit}
    >
      <label
        className={`text-xl font-bold ${docked ? "max-phone:sr-only" : "max-phone:col-span-full"}`}
        htmlFor={id}
      >
        {label}
      </label>
      <input
        {...field}
        id={id}
        className="min-h-13 w-full rounded-sm bg-paper px-4 text-lg text-ink focus-visible:outline-field"
        autoComplete="off"
        maxLength={500}
      />
      <button
        className="btn min-h-13 bg-field px-6.5 text-ink focus-visible:outline-field enabled:hover:bg-field-light"
        disabled={busy}
      >
        Ask
      </button>
    </form>
  );
}
