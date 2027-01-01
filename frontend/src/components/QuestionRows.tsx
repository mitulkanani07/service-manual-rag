import type { ReactNode } from "react";

type Row = { question: string; about?: ReactNode; onAsk: () => void };

/** Questions as rows with lines between them. A click asks the question. */
export function QuestionRows({ rows, small }: { rows: Row[]; small?: boolean }) {
  const line = small ? "border-t last:border-b" : "border-t-2 last:border-b-2";
  const size = small ? "py-2.75" : "py-3.75 text-xl";
  return (
    <ul className={small ? "mt-2" : undefined}>
      {rows.map(({ question, about, onAsk }) => (
        <li key={question} className={`border-ink ${line}`}>
          <button
            className={`grid w-full grid-cols-[1fr_auto] items-center gap-x-6 gap-y-0.5 font-bold hover:bg-tint hover:shadow-row max-phone:grid-cols-1 ${size}`}
            onClick={onAsk}
          >
            {about ? (
              <span>
                {question}
                <small className="font-normal text-quiet">{about}</small>
              </span>
            ) : (
              question
            )}
            {!small && <u className="text-base">Ask</u>}
          </button>
        </li>
      ))}
    </ul>
  );
}
