"use client";

import type { Notice, Role } from "@/lib/api";
import { markOf } from "@/lib/places";
import { shortOf } from "@/lib/text";
import { RuleDetails } from "./RuleDetails";
import { Swatch } from "./Swatch";

type Props = {
  notices: Notice[];
  role: Role;
  open: string | null;
  setOpen: (code: string | null) => void;
  onAsk: (question: string) => void;
};

export function RuleList({ notices, ...rest }: Props) {
  if (!notices.length) return null;
  return (
    <section className="px-pad pt-8.5 pb-18">
      <Group title="What you must do" notices={notices.filter((n) => !n.only_if)} {...rest} />
      <Group title="Only if you have this part" notices={notices.filter((n) => n.only_if)} {...rest} />
    </section>
  );
}

function Group({ title, notices, ...rest }: Props & { title: string }) {
  if (!notices.length) return null;
  return (
    <div className="not-first:mt-11">
      <h2 className="mb-3.5">{title}</h2>
      {notices.map((notice) => (
        <Rule key={notice.doc_code} notice={notice} {...rest} />
      ))}
    </div>
  );
}

function Rule({
  notice,
  role,
  open,
  setOpen,
  onAsk,
}: Omit<Props, "notices"> & { notice: Notice }) {
  const short = shortOf(notice);
  const isOpen = open === notice.doc_code;
  const once = short.how_often === "One time";
  return (
    <article className="border-t-2 border-ink last:border-b-2" id={`rule-${notice.doc_code}`}>
      <button
        className="grid w-full grid-cols-[20px_minmax(0,.8fr)_minmax(0,1.9fr)_minmax(0,1fr)_78px] items-start gap-x-4.5 gap-y-1 py-4.5 hover:bg-tint hover:shadow-row max-laptop:grid-cols-[20px_minmax(0,1fr)_minmax(0,1.9fr)_72px] max-phone:grid-cols-[20px_minmax(0,1fr)_auto]"
        aria-expanded={isOpen}
        onClick={() => setOpen(isOpen ? null : notice.doc_code)}
      >
        <Swatch className="mt-0.5" mark={markOf(notice)} />
        <h3>{short.name}</h3>
        <span className="max-phone:col-[2/-1]">{short.todo}</span>
        <span className="max-laptop:col-3 max-phone:col-[2/-1]">
          <b className="block">{short.how_often}</b>
          {once && (
            <small className="text-quiet">
              This notice counts since {notice.effective_on.slice(0, 4)}. Look in the logbook if it
              was done.
            </small>
          )}
        </span>
        <u className="text-right max-laptop:col-4 max-laptop:row-1 max-phone:col-3">
          {isOpen ? "Close" : "Details"}
        </u>
      </button>
      {isOpen && <RuleDetails notice={notice} role={role} onAsk={onAsk} />}
    </article>
  );
}
