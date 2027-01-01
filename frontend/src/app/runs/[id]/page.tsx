import type { Metadata } from "next";
import { Suspense } from "react";
import { PageLoading } from "@/components/PageHead";
import { RunView } from "@/components/RunView";

export const metadata: Metadata = { title: "Under the hood" };

export default function Page({ params }: PageProps<"/runs/[id]">) {
  return (
    <main>
      <Suspense fallback={<PageLoading>Loading the steps of this answer</PageLoading>}>
        {params.then(({ id }) => (
          <RunView id={id} />
        ))}
      </Suspense>
    </main>
  );
}
