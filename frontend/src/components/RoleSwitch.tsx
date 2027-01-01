"use client";

import type { Role } from "@/lib/api";
import { chooseRole } from "@/lib/conversation";
import { roleStore } from "@/lib/session";

const ROLES: [Role, string][] = [
  ["technician", "Technician"],
  ["manager", "Manager"],
];

/** Only imitates a login. The backend decides what each role may read. */
export function RoleSwitch({ title, tall }: { title: string; tall?: boolean }) {
  const role = roleStore.useValue();
  return (
    <div className="flex-none">
      <p className="mb-1.25 text-sm">{title}</p>
      <div
        className="flex overflow-hidden rounded-sm border-2 border-ink bg-paper"
        role="group"
        aria-label={title}
      >
        {ROLES.map(([id, name]) => (
          <button
            key={id}
            className={`flex-1 px-4.5 aria-pressed:bg-ink aria-pressed:font-bold aria-pressed:text-paper ${tall ? "min-h-13" : "min-h-11"}`}
            aria-pressed={role === id}
            onClick={() => chooseRole(id)}
          >
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}
