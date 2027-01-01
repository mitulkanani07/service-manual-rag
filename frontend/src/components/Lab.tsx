"use client";

import { type CSSProperties, useRef, useState } from "react";
import { type EvalQuestion, type EvalResult, useApi } from "@/lib/api";
import { scrollTo } from "@/lib/scroll";
import { day } from "@/lib/text";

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
        <section className="labhead" role={error ? "alert" : "status"}>
          <h1>{error ? "The test results could not be loaded." : "Loading the test results"}</h1>
          {error && (
            <p>
              {error}{" "}
              <button className="link" onClick={reload}>
                Try again
              </button>
            </p>
          )}
        </section>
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
        <section className="labhead">
          <h1>There are no test results yet.</h1>
          <p>Run the evaluation in the backend folder first. The README shows the command.</p>
        </section>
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
      <section className="labhead">
        <h1>
          {repeated ? "On average, basic" : "Basic"} RAG got {average(rightInEachRun(basic))} of{" "}
          {all} questions right. This system got {average(rightInEachRun(full))}.
        </h1>
        <p>
          {repeated && sameRuns
            ? `We asked both systems the same ${all} questions ${runs} times, because an AI does not always give the same answer.`
            : `We asked both systems the same ${all} questions.`}{" "}
          Each block is one question. Click a block to compare the two answers.
        </p>
      </section>

      <section className={`board ${repeated ? "repeated" : ""}`} aria-label="Results">
        <div className="row names" style={columns}>
          <span />
          <div className="kinds">
            {kinds.map(({ name }) => (
              <span key={name}>{name}</span>
            ))}
          </div>
          <span />
        </div>
        {rows.map((row) => {
          const result = of(row.id)!;
          const each = rightInEachRun(result);
          return (
            <div className="row" style={columns} key={row.id}>
              <div>
                <h2>{row.name}</h2>
                <p>{row.text}</p>
              </div>
              <div className="kinds">
                {kinds.map(({ name, ids }) => (
                  <div className="kind" key={name}>
                    <span>{name}</span>
                    <div className="cells" style={{ "--n": ids.length } as CSSProperties}>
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
              <p className="score">
                {average(each)}
                {each.length > 1 && <small>Runs: {each.join(", ")}</small>}
              </p>
            </div>
          );
        })}
        <div className="key">
          <span>
            <i className="cell" />
            {repeated ? "Right every time" : "Right"}
          </span>
          {repeated && (
            <span>
              <i className="cell no" style={{ "--share": "50%" } as CSSProperties} />
              Right sometimes
            </span>
          )}
          <span>
            <i className="cell no" />
            {repeated ? "Wrong every time" : "Wrong"}
          </span>
          <button className="link" aria-expanded={between} onClick={() => setBetween(!between)}>
            {between ? "Hide the steps in between" : "Show the steps in between"}
          </button>
        </div>
        <div className="filters" role="group" aria-label="Which questions">
          {filters.map(([id, name]) => (
            <button key={id} aria-pressed={filter === id} onClick={() => chooseFilter(id)}>
              {name} ({ids.filter((question) => fits(question, id)).length})
            </button>
          ))}
        </div>
      </section>

      <section className="compare" ref={details} aria-live="polite">
        <h2>{ours.question}</h2>
        <p className="quiet">
          {kind?.text} Asked for a Cessna {ours.model}, serial number {ours.serial}.
        </p>
        <div className="pair">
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
      <p className="quiet about">
        {all} {split === "dev" ? "practice" : "hidden"} questions
        {repeated && sameRuns && `, ${runs} times each`}, {day(full.date)}. The answers come from{" "}
        {full.models.answer}. Fixed rules decide what is right, not an AI. One question is{" "}
        {100 / all} points, so a difference of one question means little.
        {split === "dev" && " The final test with hidden questions comes later."}
      </p>
    </main>
  );
}

/** Dark is right and crossed out is wrong. Right 2 of 3 times: two thirds are dark, as on a fuel
 * gauge. */
function Gauge({ answers }: { answers: EvalQuestion[] }) {
  return <i {...gauge(answers)} />;
}

function gauge(answers: EvalQuestion[]) {
  const share = shareRight(answers);
  return {
    className: `cell ${share === 1 ? "" : "no"}`,
    style: { "--share": `${100 * share}%` } as CSSProperties,
  };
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
  const { className, style } = gauge(answers);
  return (
    <button
      className={`${className} ${selected ? "sel" : ""} ${faded ? "faded" : ""}`}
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
    <div>
      <h3>
        <Gauge answers={answers} />
        {system}: {verdict(answers)}
      </h3>
      {answers.length > 1 && (
        <div className="runs" role="group" aria-label={`Answers of ${system}`}>
          {answers.map((one, i) => (
            <button key={i} aria-pressed={i === shown} onClick={() => setShown(i)}>
              Run {i + 1}: {verdict([one])}
            </button>
          ))}
        </div>
      )}
      <p>{answer?.replace(/ ?\[S\d+(, S\d+)*\]/g, "") ?? "No answer, because of an error."}</p>
    </div>
  );
}
