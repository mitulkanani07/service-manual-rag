import type { Metadata } from "next";
import { Ask } from "@/components/Ask";

export const metadata: Metadata = { title: "Ask a question" };

export default function Page() {
  return <Ask />;
}
