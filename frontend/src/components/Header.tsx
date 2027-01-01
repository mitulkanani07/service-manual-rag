"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";
import { useDemo } from "@/lib/demo";
import { roleStore } from "@/lib/session";

const PAGES = [
  { href: "/", name: "My airplane" },
  { href: "/ask", name: "Ask", rest: " a question" },
  { href: "/lab", name: "Test results" },
  { href: "/documents", name: "Documents" },
];

export function Header() {
  return (
    <>
      <Strip />
      <header className="flex min-h-16 items-center gap-x-[clamp(18px,2.6vw,36px)] bg-field px-pad max-phone:flex-wrap max-phone:pt-1.5">
        <Link
          className="mr-auto inline-flex min-h-11 items-center gap-2.75 text-lg font-bold no-underline"
          href="/"
        >
          <svg className="h-6.75 w-7.5 fill-ink" viewBox="0 0 34 30" aria-hidden="true">
            <path d="M1 29 L17 1 H29 L33 29Z" />
            <path className="fill-none stroke-field stroke-4" d="M10.4 12.5 H31" />
          </svg>
          <span>Airplane Safety Rules</span>
        </Link>
        {/* The address of /runs/[id] is only known when a person opens it. */}
        <Suspense fallback={<Menu here="" />}>
          <MenuHere />
        </Suspense>
      </header>
    </>
  );
}

function Strip() {
  const { saved } = useDemo(roleStore.useValue());
  return (
    <p className="bg-ink px-pad py-1.25 text-xs text-paper">
      Demo with 15 notices{saved && " and saved answers"}. Not complete. Not for real maintenance.
    </p>
  );
}

function MenuHere() {
  return <Menu here={usePathname()} />;
}

function Menu({ here }: { here: string }) {
  return (
    <nav
      className="flex gap-x-[clamp(16px,2.4vw,34px)] max-phone:w-full max-phone:justify-between max-phone:gap-0 max-phone:text-md"
      aria-label="Main"
    >
      {PAGES.map(({ href, name, rest }) => (
        <Link
          key={href}
          className="flex min-h-11 items-center border-y-3 border-transparent whitespace-pre no-underline hover:border-b-ink aria-[current]:border-b-ink phone:aria-[current]:font-bold"
          href={href}
          aria-current={href === here ? "page" : undefined}
        >
          {name}
          {rest && <span className="max-phone:hidden">{rest}</span>}
        </Link>
      ))}
    </nav>
  );
}
