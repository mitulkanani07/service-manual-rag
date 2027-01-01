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
import { AskBar } from "./AskBar";
import { PlaneView } from "./PlaneView";
import { RuleList } from "./RuleList";
import { Swatch } from "./Swatch";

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
      <section className="relative -mt-px overflow-x-clip bg-field max-desktop:grid max-desktop:grid-cols-[minmax(0,1fr)_340px] max-desktop:items-start max-desktop:gap-x-7 max-phone:block">
        <div className="absolute top-5.5 left-pad z-1 w-[min(560px,42vw)] max-desktop:relative max-desktop:inset-auto max-desktop:w-auto max-desktop:pt-5 max-desktop:pl-pad max-phone:pr-pad">
          <h1>{title}</h1>
          {notices.length > 0 && (
            <p className="mt-3 w-fit text-xl">Click a label on the airplane to see what to do.</p>
          )}
          {rules.error && (
            <p className="mt-3 w-fit text-xl" role="alert">
              {rules.error}{" "}
              <button className="link" onClick={rules.reload}>
                Try again
              </button>
            </p>
          )}
          {rules.data && !notices.length && (
            <p className="mt-3 w-fit text-xl">It does not mean that no rule exists.</p>
          )}
          <ul className="mt-3.5 grid justify-items-start gap-1.75">
            {maybe > 0 && must > 0 && (
              <li className="flex items-center gap-2.5">
                <Swatch mark="must" />
                {must} you must follow
              </li>
            )}
            {maybe > 0 && (
              <li className="flex items-center gap-2.5">
                <Swatch mark="maybe" />
                {maybe} only if you have the part
              </li>
            )}
            {!airplane.model.startsWith("172") && <li>The drawing shows a Cessna 172.</li>}
          </ul>
          {/* A number that looks mistyped. Must not be overlooked. */}
          {rules.data?.hint && (
            <p className="mt-3 w-fit max-w-[25em] rounded-sm border-2 border-ink bg-paper px-3 py-2 text-md">
              {rules.data.hint}
            </p>
          )}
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
      <AskBar
        // Another airplane brings its own example.
        key={airplane.serial}
        id="first-question"
        label="Or ask a question"
        name="question"
        defaultValue={examplesFor(airplane)[0]}
        placeholder="For example: When must I check the seat rails?"
        onSubmit={submit}
      />
      <RuleList notices={notices} role={role} open={open} setOpen={setOpen} onAsk={ask} />
    </main>
  );
}
