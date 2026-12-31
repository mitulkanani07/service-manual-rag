"use client";

import type { Notice, Role } from "@/lib/api";
import { markOf } from "@/lib/places";
import { shortOf } from "@/lib/text";
import { RuleDetails } from "./RuleDetails";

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
    <section className="rules">
      <Group title="What you must do" notices={notices.filter((n) => !n.only_if)} {...rest} />
      <Group title="Only if you have this part" notices={notices.filter((n) => n.only_if)} {...rest} />
    </section>
  );
}

function Group({ title, notices, ...rest }: Props & { title: string }) {
  if (!notices.length) return null;
  return (
    <div className="group-of-rules">
      <h2>{title}</h2>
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
    <article className="rule" id={`rule-${notice.doc_code}`}>
      <button aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : notice.doc_code)}>
        <span className={`sw ${markOf(notice)}`} />
        <h3>{short.name}</h3>
        <span className="what">{short.todo}</span>
        <span className="when">
          <b>{short.how_often}</b>
          {once && (
            <small>
              This notice counts since {notice.effective_on.slice(0, 4)}. Look in the logbook if it
              was done.
            </small>
          )}
        </span>
        <u>{isOpen ? "Close" : "Details"}</u>
      </button>
      {isOpen && <RuleDetails notice={notice} role={role} onAsk={onAsk} />}
    </article>
  );
}
