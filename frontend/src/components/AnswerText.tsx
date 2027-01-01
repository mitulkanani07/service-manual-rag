import type { ReactNode } from "react";
import type { Citation } from "@/lib/api";

export const letter = (index: number) => "ABCDEFGH"[index] ?? String(index + 1);

type Props = {
  text: string;
  citations?: Citation[];
  now?: number;
  onSource?: (index: number) => void;
  className?: string;
};

/** The answer as normal text elements. It is never inserted as HTML, because its words come from
 * documents and from a model. */
export function AnswerText({ text, className = "", ...sources }: Props) {
  const blocks: ReactNode[] = [];
  let items: ReactNode[] = [];
  const endList = () => {
    if (items.length) blocks.push(
        <ol key={blocks.length} className="not-first:mt-3">
          {items}
        </ol>,
      );
    items = [];
  };
  for (const line of text.trim().split(/\n+/)) {
    const item = line.match(/^\s*(?:(\d+)\.|[-*•]) (.*)/);
    if (item) {
      items.push(
        <li key={items.length} className="grid grid-cols-[1.6em_1fr] not-first:mt-3">
          <b>{item[1] ?? "–"}</b>
          <span>
            <Line text={item[2]} {...sources} />
          </span>
        </li>,
      );
    } else {
      endList();
      blocks.push(
        <p key={blocks.length} className="not-first:mt-3">
          <Line text={line} {...sources} />
        </p>,
      );
    }
  }
  endList();
  return <div className={`max-w-[37em] text-xl leading-[1.6] ${className}`}>{blocks}</div>;
}

/** "**bold**" and "word [S1, S2]." One source needs no letters, because it is named under the
 * answer. */
const PARTS = /(\*\*.+?\*\*|[^\s[\]*]* ?\[S\d+(?:, ?S?\d+)*\][.,:;)]*)/;
const CITED = /^(\S*) ?\[(S\d[^\]]*)\](\S*)$/;

function Line({ text, citations = [], now, onSource }: Props) {
  return text.split(PARTS).map((part, i) => {
    if (part.startsWith("**")) return <b key={i}>{part.slice(2, -2)}</b>;
    const cited = part.match(CITED);
    if (!cited) return part;
    const [, word, sources, end] = cited;
    if (citations.length < 2) return word + end;
    const letters = (sources.match(/\d+/g) ?? []).map((n) => {
      const index = citations.findIndex((citation) => citation.source === `S${n}`);
      if (index < 0) return null;
      return (
        <button
          key={n}
          className={`ml-1 inline-grid h-6 min-w-6 place-items-center rounded-[3px] text-sm font-bold ${now === index ? "bg-ink text-paper" : "bg-field"}`}
          aria-label={`Source ${letter(index)}`}
          onClick={() => onSource?.(index)}
        >
          {letter(index)}
        </button>
      );
    });
    // A letter stays on the same line as the word before it.
    return (
      <span className="whitespace-nowrap" key={i}>
        {word}
        {letters}
        {end}
      </span>
    );
  });
}
