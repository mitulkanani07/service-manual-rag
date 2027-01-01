"use client";

import { type CSSProperties, useRef, useState } from "react";
import { type EvalQuestion, type EvalResult, useApi } from "@/lib/api";
import { scrollTo } from "@/lib/scroll";
import { day } from "@/lib/text";
import { PageHead } from "./PageHead";

/** Same order as PIPELINES in backend/app/pipeline.py. Two rows are closed at the start. */
const ROWS = [
  { id: "basic", name: "Basic RAG", text: "Finds text that sounds similar" },
  {
    id: "hybrid",
    name: "With filters",
    text: "Also finds exact codes, and only uses documents for this airplane",
    between: true,
  },
  {
    id: "rerank",
    name: "With sorting",
    text: "Also leaves out old notices, rewrites the question and sorts the results",
    between: true,
  },
  {
    id: "full",
    name: "This system",
    text: "Only documents for this airplane, no old notices, every number checked",
  },
];

const KINDS = [
  { types: ["lookup"], name: "Find a value", text: "The answer is one value in one notice." },
  { types: ["code"], name: "Part numbers", text: "The question is about an exact code." },
  {
    types: ["serial"],
    name: "Serial number",
    text: "The right notice depends on the serial number of the airplane.",
  },
  {
    types: ["replaced"],
    name: "Old and new notice",
    text: "The old notice says something else. Only the new one counts.",
  },
  { types: ["two_part"], name: "Two in one", text: "Two questions in one sentence." },
  {
    types: ["follow_up"],
    name: "Follow-up",
    text: "It only makes sense after the question before it.",
  },
  {
    types: ["not_found"],
    name: "No answer exists",
    text: "The documents have no answer, so the system must say so.",
  },
  {
    types: ["manager_only", "hidden_instruction"],
    name: "Private or tricky",
    text: "Private papers, or text that tries to trick the AI.",
  },
];

type Filter = "all" | "better" | "wrong";

/** A file holds every question once for each run. */
const answersTo = (result: EvalResult, id: string) => result.questions.filter((q) => q.id === id);
const timesRight = (answers: EvalQuestion[]) => answers.filter((a) => a.score.correct).length;
const shareRight = (answers: EvalQuestion[]) => timesRight(answers) / answers.length;

/** "right", "wrong", or "right 2 of 3 times" */
function verdict(answers: EvalQuestion[]) {
  const right = timesRight(answers);
  if (right === answers.length) return "right";
  return right ? `right ${right} of ${answers.length} times` : "wrong";
}

/** How many questions were right in each run, such as [17, 18, 17]. */
function rightInEachRun({ questions }: EvalResult) {
  const runs = [...new Set(questions.map((q) => q.run ?? 1))].sort((a, b) => a - b);
  return runs.map((run) => timesRight(questions.filter((q) => (q.run ?? 1) === run)));
}

/** 17.33 -> "17.3", 18 -> "18" */
function average(numbers: number[]) {
  const sum = numbers.reduce((total, n) => total + n, 0);
  return String(Math.round((10 * sum) / numbers.length) / 10);
}

export function Lab() {
  const { data, error, reload } = useApi<EvalResult[]>("/api/evals", "technician");
  if (error || !data) {
    return (
      <main>
        <PageHead
          role={error ? "alert" : "status"}
          title={error ? "The test results could not be loaded." : "Loading the test results"}
        >
          {error && (
            <>
              {error}{" "}
              <button className="link" onClick={reload}>
                Try again
              </button>
            </>
          )}
        </PageHead>
      </main>
    );
  }
  // The final test counts more than the practice questions, once it exists.
  const complete = (split: string) =>
    ["basic", "full"].every((p) => data.some((r) => r.pipeline === p && r.split === split));
  const split = ["test", "dev"].find(complete);
  if (!split) {
    return (
      <main>
        <PageHead title="There are no test results yet.">
          Run the evaluation in the backend folder first. The README shows the command.
        </PageHead>
      </main>
    );
  }
  return <Results results={data.filter((result) => result.split === split)} split={split} />;
}

function Results({ results, split }: { results: EvalResult[]; split: string }) {
  const of = (pipeline: string) => results.find((result) => result.pipeline === pipeline);
  const basic = of("basic")!;
  const full = of("full")!;
  const [filter, setFilter] = useState<Filter>("all");
  const [between, setBetween] = useState(false);
  const runs = rightInEachRun(full).length;
  const repeated = runs > 1;
  const sameRuns = rightInEachRun(basic).length === runs;
  const fits = (id: string, wanted: Filter) => {
    const ours = shareRight(answersTo(full, id));
    if (wanted === "better") return ours > shareRight(answersTo(basic, id));
    if (wanted === "wrong") return ours < 1;
    return true;
  };
  const filters: [Filter, string][] = [
    ["all", "All questions"],
    [
      "better",
      repeated ? "This system better than basic RAG" : "Basic RAG wrong, this system right",
    ],
    ["wrong", repeated ? "This system wrong at least once" : "This system wrong"],
  ];
  const ids = [...new Set(full.questions.map((question) => question.id))];
  // Starts with the story of the old and the new notice, because it is the clearest one.
  const story = ids.find((id) => id.startsWith("replaced") && fits(id, "better"));
  const [selected, setSelected] = useState(story ?? ids[0]);
  const details = useRef<HTMLElement>(null);

  const choose = (id: string) => {
    setSelected(id);
    const top = details.current?.getBoundingClientRect().top ?? 0;
    if (top > innerHeight - 160) scrollTo(details.current, "nearest");
  };
  const chooseFilter = (next: Filter) => {
    setFilter(next);
    const first = ids.find((id) => fits(id, next));
    if (first && !fits(selected, next)) setSelected(first);
  };

  const kinds = KINDS.map((kind) => ({
    ...kind,
    ids: ids.filter((id) => kind.types.includes(answersTo(full, id)[0].type)),
  })).filter((kind) => kind.ids.length);
  const columns = {
    "--cols": kinds.map((kind) => `minmax(0, ${kind.ids.length}fr)`).join(" "),
  } as CSSProperties;
  const rows = ROWS.filter((row) => of(row.id) && (between || !row.between));
  const [ours] = answersTo(full, selected);
  const kind = kinds.find(({ ids }) => ids.includes(selected));
  const all = ids.length;

  return (
    <main>
      <PageHead
        title={
          <>
            {repeated ? "On average, basic" : "Basic"} RAG got {average(rightInEachRun(basic))} of{" "}
            {all} questions right. This system got {average(rightInEachRun(full))}.
          </>
        }
      >
        {repeated && sameRuns
          ? `We asked both systems the same ${all} questions ${runs} times, because an AI does not always give the same answer.`
          : `We asked both systems the same ${all} questions.`}{" "}
        Each block is one question. Click a block to compare the two answers.
      </PageHead>

      <section
        className={`-mt-px bg-field px-pad pt-3.5 pb-5.5 ${repeated ? "[--score:112px]" : "[--score:62px]"}`}
        aria-label="Results"
      >
        <div className={`${ROW} items-end pt-2 max-wide:hidden`} style={columns}>
          <span />
          <div className="grid grid-cols-(--cols) gap-2.5">
            {kinds.map(({ name }) => (
              <span key={name} className="text-xs leading-[1.25]">
                {name}
              </span>
            ))}
          </div>
          <span />
        </div>
        {rows.map((row) => {
          const result = of(row.id)!;
          const each = rightInEachRun(result);
          return (
            <div
              className={`${ROW} items-center py-2 max-wide:grid-cols-[1fr_auto]`}
              style={columns}
              key={row.id}
            >
              <div>
                <h2 className="text-2xl">{row.name}</h2>
                <p className="text-sm leading-[1.4]">{row.text}</p>
              </div>
              <div className="grid grid-cols-(--cols) gap-2.5 max-wide:col-span-full max-wide:row-2 max-wide:mt-2.5 max-wide:flex max-wide:flex-wrap max-wide:items-end max-wide:gap-x-3.5 max-wide:gap-y-3">
                {kinds.map(({ name, ids }) => (
                  <div className="max-wide:w-min" key={name}>
                    <span className="mb-1.25 hidden text-xs leading-[1.25] max-wide:block">{name}</span>
                    <div
                      className="grid grid-cols-[repeat(var(--n),minmax(0,1fr))] gap-0.5 max-wide:grid-cols-[repeat(var(--n),26px)] max-wide:gap-0.75"
                      style={{ "--n": ids.length } as CSSProperties}
                    >
                      {ids.map((id) => (
                        <Block
                          key={id}
                          system={row.name}
                          answers={answersTo(result, id)}
                          selected={id === selected}
                          faded={!fits(id, filter)}
                          onClick={() => choose(id)}
                        />
                      ))}
                    </div>
                  </div>
                ))}
              </div>
              <p className="text-right text-score font-bold">
                {average(each)}
                {each.length > 1 && <small className="mt-1.5 text-xs leading-[1.25] font-normal">Runs: {each.join(", ")}</small>}
              </p>
            </div>
          );
        })}
        <div className="mt-2 ml-53 flex flex-wrap items-center gap-x-6.5 gap-y-2 text-md max-wide:ml-0">
          <span className={KEY}>
            <Gauge share={1} />
            {repeated ? "Right every time" : "Right"}
          </span>
          {repeated && (
            <span className={KEY}>
              <Gauge share={0.5} />
              Right sometimes
            </span>
          )}
          <span className={KEY}>
            <Gauge share={0} />
            {repeated ? "Wrong every time" : "Wrong"}
          </span>
          <button className="link" aria-expanded={between} onClick={() => setBetween(!between)}>
            {between ? "Hide the steps in between" : "Show the steps in between"}
          </button>
        </div>
        <div
          className="mt-2.5 ml-53 flex flex-wrap gap-2 max-wide:ml-0"
          role="group"
          aria-label="Which questions"
        >
          {filters.map(([id, name]) => (
            <button
              key={id}
              className="min-h-11 rounded-sm border-2 border-ink px-3.5 py-1 aria-pressed:bg-ink aria-pressed:font-bold aria-pressed:text-paper"
              aria-pressed={filter === id}
              onClick={() => chooseFilter(id)}
            >
              {name} ({ids.filter((question) => fits(question, id)).length})
            </button>
          ))}
        </div>
      </section>

      <section className="px-pad pt-8 pb-5" ref={details} aria-live="polite">
        <h2>{ours.question}</h2>
        <p className="mt-2 text-md text-quiet">
          {kind?.text} Asked for a Cessna {ours.model}, serial number {ours.serial}.
        </p>
        <div className="mt-5 grid grid-cols-2 border-2 border-ink max-tablet:grid-cols-1">
          <Answers
            key={`basic ${selected}`}
            system="Basic RAG"
            answers={answersTo(basic, selected)}
          />
          <Answers
            key={`full ${selected}`}
            system="This system"
            answers={answersTo(full, selected)}
          />
        </div>
      </section>
      <p className="max-w-[70em] px-pad pb-14 text-md text-quiet">
        {all} {split === "dev" ? "practice" : "hidden"} questions
        {repeated && sameRuns && `, ${runs} times each`}, {day(full.date)}. The answers come from{" "}
        {full.models.answer}. Fixed rules decide what is right, not an AI. One question is{" "}
        {100 / all} points, so a difference of one question means little.
        {split === "dev" && " The final test with hidden questions comes later."}
      </p>
    </main>
  );
}

const ROW = "grid grid-cols-[190px_minmax(0,1fr)_var(--score)] gap-x-5.5";
const KEY = "flex items-center gap-2.5";

/** Dark is right and crossed out is wrong. Right 2 of 3 times: two thirds are dark, as on a fuel
 * gauge. */
function gauge(share: number, edge: string) {
  const look =
    share === 1
      ? "bg-ink"
      : `bg-gauge after:absolute after:inset-x-0 after:top-0 after:bottom-(--share) after:rounded-xs after:bg-crossed after:inset-ring-must ${edge}`;
  return {
    className: `relative block rounded-xs ${look}`,
    style: { "--share": `${100 * share}%` } as CSSProperties,
  };
}

/** The small one, next to words. */
function Gauge({ share }: { share: number }) {
  const { className, style } = gauge(share, "after:inset-ring-2");
  return <i className={`${className} h-5.5 w-3.5`} style={style} />;
}

type BlockProps = {
  system: string;
  answers: EvalQuestion[];
  selected: boolean;
  faded: boolean;
  onClick: () => void;
};

function Block({ system, answers, selected, faded, onClick }: BlockProps) {
  if (!answers.length) return <span />;
  const { className, style } = gauge(
    shareRight(answers),
    "after:inset-ring-3 max-wide:after:inset-ring-2",
  );
  const outline = selected ? "z-1 outline-4 outline-offset-2 outline-ink" : "";
  return (
    <button
      className={`${className} h-[clamp(52px,6vw,88px)] hover:z-1 hover:outline-3 hover:outline-offset-2 hover:outline-paper max-wide:h-9.5 ${outline} ${faded ? "cursor-default opacity-22" : ""}`}
      style={style}
      aria-label={`${system}: ${verdict(answers)}. ${answers[0].question}`}
      aria-pressed={selected}
      disabled={faded}
      onClick={onClick}
    />
  );
}

function Answers({ system, answers }: { system: string; answers: EvalQuestion[] }) {
  const [shown, setShown] = useState(0);
  const { answer } = answers[shown];
  return (
    <div className="px-6.5 py-5.5 not-first:border-l-2 not-first:border-ink not-first:bg-tint max-tablet:not-first:border-t-2 max-tablet:not-first:border-l-0 max-phone:px-4 max-phone:py-4.5">
      <h3 className="flex items-center gap-2.5">
        <Gauge share={shareRight(answers)} />
        {system}: {verdict(answers)}
      </h3>
      {answers.length > 1 && (
        <div className="mt-3 mb-3.5 flex flex-wrap" role="group" aria-label={`Answers of ${system}`}>
          {answers.map((one, i) => (
            <button
              key={i}
              className="-mr-0.5 -mb-0.5 min-h-9 border-2 border-ink bg-paper px-3 py-0.5 text-sm aria-pressed:bg-ink aria-pressed:font-bold aria-pressed:text-paper max-phone:flex-[1_0_auto] max-phone:px-1.5"
              aria-pressed={i === shown}
              onClick={() => setShown(i)}
            >
              Run {i + 1}: {verdict([one])}
            </button>
          ))}
        </div>
      )}
      <p className="mt-2.5 whitespace-pre-line">
        {answer?.replace(/ ?\[S\d+(, S\d+)*\]/g, "") ?? "No answer, because of an error."}
      </p>
    </div>
  );
}
