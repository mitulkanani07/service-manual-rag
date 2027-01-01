import type { Metadata } from "next";
import { B612, B612_Mono } from "next/font/google";
import { Header } from "@/components/Header";
import "./globals.css";

// Made for cockpit screens.
const b612 = B612({ variable: "--font-b612", weight: ["400", "700"], subsets: ["latin"] });
const b612Mono = B612_Mono({ variable: "--font-b612-mono", weight: "400", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: "My airplane | Airplane Safety Rules", template: "%s | Airplane Safety Rules" },
  description: "Which safety rules count for this airplane, and what must the owner do? A demo.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${b612.variable} ${b612Mono.variable} scheme-light`}>
      <body className="overflow-x-clip bg-paper text-base leading-[1.55] text-ink">
        <Header />
        {children}
      </body>
    </html>
  );
}
