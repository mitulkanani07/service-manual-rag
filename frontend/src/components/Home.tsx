"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { type NoticeList, useApi } from "@/lib/api";
import { startWith } from "@/lib/conversation";
import { examplesFor } from "@/lib/examples";
import { airplaneStore, roleStore } from "@/lib/session";
import { scrollTo } from "@/lib/scroll";
import { count } from "@/lib/text";
import { AirplanePicker } from "./AirplanePicker";
import { PlaneView } from "./PlaneView";
import { RuleList } from "./RuleList";

export function Home() {
  const airplane = airplaneStore.useValue();
  const role = roleStore.useValue();
  const router = useRouter();
  const [picking, setPicking] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [rolling, setRolling] = useState(false);
  const rules = useApi<NoticeList>(
    `/api/airplanes/${airplane.model}/${airplane.serial}/notices`,
    role,
  );
  const notices = rules.data?.notices ?? [];
  const maybe = notices.filter((notice) => notice.only_if).length;
  const must = notices.length - maybe;

  const ask = (question: string) => {
    startWith(question);
    router.push("/ask");
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const question = String(new FormData(event.currentTarget).get("question"));
    if (question.trim().length >= 3) ask(question);
  };
  const arrive = () => {
    setOpen(null);
    setRolling(true);
  };
  const openFromLabel = (code: string) => {
    setOpen(code);
    // The row must be on the page before the browser can scroll to it.
    requestAnimationFrame(() => scrollTo(document.getElementById(`rule-${code}`)));
  };

  let title = "Looking for the rules of this airplane";
  if (rules.error) title = "The rules could not be loaded.";
  else if (must) title = `This airplane has ${count(must, "safety rule")} to follow.`;
  else if (maybe) title = `${count(maybe, "safety rule")} may count for this airplane.`;
  else if (rules.data) title = "None of our notices names this airplane.";

  return (
    <main>
      <section className="hero">
        <div className="say">
          <h1>{title}</h1>
          {notices.length > 0 && <p>Click a label on the airplane to see what to do.</p>}
          {rules.error && (
            <p role="alert">
              {rules.error}{" "}
              <button className="link" onClick={rules.reload}>
                Try again
              </button>
            </p>
          )}
          {rules.data && !notices.length && <p>It does not mean that no rule exists.</p>}
          <ul className="legend">
            {maybe > 0 && must > 0 && (
              <li>
                <span className="sw" />
                {must} you must follow
              </li>
            )}
            {maybe > 0 && (
              <li>
                <span className="sw maybe" />
                {maybe} only if you have the part
              </li>
            )}
            {!airplane.model.startsWith("172") && <li>The drawing shows a Cessna 172.</li>}
          </ul>
          {rules.data?.hint && <p className="hint">{rules.data.hint}</p>}
        </div>
        <AirplanePicker open={picking} setOpen={setPicking} onChange={arrive} />
        <PlaneView
          key={airplane.serial}
          airplane={airplane}
          notices={notices}
          open={open}
          onOpen={openFromLabel}
          rolling={rolling}
          onStopped={() => setRolling(false)}
        />
      </section>
      <form className="apron" onSubmit={submit}>
        <label htmlFor="first-question">Or ask a question</label>
        <input
          // Another airplane brings its own example.
          key={airplane.serial}
          id="first-question"
          name="question"
          autoComplete="off"
          maxLength={500}
          defaultValue={examplesFor(airplane)[0]}
          placeholder="For example: When must I check the seat rails?"
        />
        <button className="btn">Ask</button>
      </form>
      <RuleList notices={notices} role={role} open={open} setOpen={setOpen} onAsk={ask} />
    </main>
  );
}
