import { QuestionRows } from "./QuestionRows";

type Props = { title: string; list: string[]; onAsk: (question: string) => void };

/** Short rows below an answer or an error. A click asks the question. */
export function NextQuestions({ title, list, onAsk }: Props) {
  if (!list.length) return null;
  return (
    <div>
      <h3>{title}</h3>
      <QuestionRows small rows={list.map((question) => ({ question, onAsk: () => onAsk(question) }))} />
    </div>
  );
}
