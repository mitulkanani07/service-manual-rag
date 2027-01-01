import Link from "next/link";
import { PageHead } from "@/components/PageHead";

export default function NotFound() {
  return (
    <main>
      <PageHead title="This page does not exist.">
        Go back to <Link href="/">My airplane</Link> or <Link href="/ask">ask a question</Link>.
      </PageHead>
    </main>
  );
}
