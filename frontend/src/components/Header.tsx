"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

const PAGES = [
  { href: "/", name: "My airplane" },
  { href: "/ask", name: "Ask", rest: " a question" },
  { href: "/lab", name: "Test results" },
  { href: "/documents", name: "Documents" },
];

export function Header() {
  return (
    <>
      <p className="strip">Demo with 15 notices. Not complete. Not for real maintenance.</p>
      <header className="top">
        <Link className="brand" href="/">
          <svg viewBox="0 0 34 30" aria-hidden="true">
            <path d="M1 29 L17 1 H29 L33 29Z" />
            <path d="M10.4 12.5 H31" />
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

function MenuHere() {
  return <Menu here={usePathname()} />;
}

function Menu({ here }: { here: string }) {
  return (
    <nav aria-label="Main">
      {PAGES.map(({ href, name, rest }) => (
        <Link key={href} href={href} aria-current={href === here ? "page" : undefined}>
          {name}
          {rest && <span>{rest}</span>}
        </Link>
      ))}
    </nav>
  );
}
