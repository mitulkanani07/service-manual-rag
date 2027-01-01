type Props = { title: string; list: string[]; onAsk: (question: string) => void };

/** Short rows below an answer or an error. A click asks the question. */
export function NextQuestions({ title, list, onAsk }: Props) {
  if (!list.length) return null;
  return (
    <div>
      <h3>{title}</h3>
      <ul className="tries small">
        {list.map((question) => (
          <li key={question}>
            <button onClick={() => onAsk(question)}>{question}</button>
          </li>
        ))}
      </ul>
    </div>
  );
}
