import Link from "next/link";

export default function NotFound() {
  return (
    <main className="labhead">
      <h1>This page does not exist.</h1>
      <p>
        Go back to <Link href="/">My airplane</Link> or <Link href="/ask">ask a question</Link>.
      </p>
    </main>
  );
}
