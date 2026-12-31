import type { Metadata } from "next";
import { Lab } from "@/components/Lab";

export const metadata: Metadata = { title: "Test results" };

export default function Page() {
  return <Lab />;
}
