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
const FILTERS: [Filter, string][] = [
  ["all", "All questions"],
  ["better", "Basic RAG wrong, this system right"],
  ["wrong", "This system wrong"],
];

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
  const pair = (id: string) => [
    basic.questions.find((q) => q.id === id)!,
    full.questions.find((q) => q.id === id)!,
  ];
  const fits = (id: string, wanted: Filter) => {
    const [simple, ours] = pair(id);
    if (wanted === "better") return !simple.score.correct && ours.score.correct;
    if (wanted === "wrong") return !ours.score.correct;
    return true;
  };
  const ids = full.questions.map((question) => question.id);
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
    ids: full.questions.filter((q) => kind.types.includes(q.type)).map((q) => q.id),
  })).filter((kind) => kind.ids.length);
  const columns = {
    "--cols": kinds.map((kind) => `minmax(0, ${kind.ids.length}fr)`).join(" "),
  } as CSSProperties;
  const rows = ROWS.filter((row) => of(row.id) && (between || !row.between));
  const [simple, ours] = pair(selected);
  const kind = kinds.find(({ ids }) => ids.includes(selected));
  const { yes, of: all } = full.summary.correct;

  return (
    <main>
      <section className="labhead">
        <h1>
          Basic RAG got {basic.summary.correct.yes} of {all} questions right. This system got {yes}.
        </h1>
        <p>
          We asked both systems the same {all} questions. Each block is one question. Click a block
          to compare the two answers.
        </p>
      </section>

      <section className="board" aria-label="Results">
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
                          question={result.questions.find((q) => q.id === id)}
                          selected={id === selected}
                          faded={!fits(id, filter)}
                          onClick={() => choose(id)}
                        />
                      ))}
                    </div>
                  </div>
                ))}
              </div>
              <p className="score">{result.summary.correct.yes}</p>
            </div>
          );
        })}
        <div className="key">
          <span>
            <i className="cell" />
            Right
          </span>
          <span>
            <i className="cell no" />
            Wrong
          </span>
          <button className="link" aria-expanded={between} onClick={() => setBetween(!between)}>
            {between ? "Hide the steps in between" : "Show the steps in between"}
          </button>
        </div>
        <div className="filters" role="group" aria-label="Which questions">
          {FILTERS.map(([id, name]) => (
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
          <Answer system="Basic RAG" question={simple} />
          <Answer system="This system" question={ours} />
        </div>
      </section>
      <p className="quiet about">
        {all} {split === "dev" ? "practice" : "hidden"} questions, {day(full.date)}. The answers and
        the scores come from {full.models.answer}. One question is {100 / all} points, so a
        difference of one question means little.
        {split === "dev" && " The final test with hidden questions comes later."}
      </p>
    </main>
  );
}

type BlockProps = {
  system: string;
  question?: EvalQuestion;
  selected: boolean;
  faded: boolean;
  onClick: () => void;
};

function Block({ system, question, selected, faded, onClick }: BlockProps) {
  if (!question) return <span />;
  const { correct } = question.score;
  return (
    <button
      className={`cell ${correct ? "" : "no"} ${selected ? "sel" : ""} ${faded ? "faded" : ""}`}
      aria-label={`${system}: ${correct ? "right" : "wrong"}. ${question.question}`}
      aria-pressed={selected}
      disabled={faded}
      onClick={onClick}
    />
  );
}

function Answer({ system, question }: { system: string; question: EvalQuestion }) {
  const { correct } = question.score;
  return (
    <div>
      <h3>
        <i className={`cell ${correct ? "" : "no"}`} />
        {system}: {correct ? "right" : "wrong"}
      </h3>
      <p>{question.answer.replace(/ ?\[S\d+(, S\d+)*\]/g, "")}</p>
    </div>
  );
}
