import type { Metadata } from "next";
import { Suspense } from "react";
import { RunView } from "@/components/RunView";

export const metadata: Metadata = { title: "Under the hood" };

export default function Page({ params }: PageProps<"/runs/[id]">) {
  return (
    <main>
      <Suspense fallback={<p className="labhead">Loading the steps of this answer</p>}>
        {params.then(({ id }) => (
          <RunView id={id} />
        ))}
      </Suspense>
    </main>
  );
}
