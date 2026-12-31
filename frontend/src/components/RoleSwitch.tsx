"use client";

import type { Role } from "@/lib/api";
import { chooseRole } from "@/lib/conversation";
import { roleStore } from "@/lib/session";

const ROLES: [Role, string][] = [
  ["technician", "Technician"],
  ["manager", "Manager"],
];

/** Only imitates a login. The backend decides what each role may read. */
export function RoleSwitch({ title }: { title: string }) {
  const role = roleStore.useValue();
  return (
    <div className="role">
      <p>{title}</p>
      <div role="group" aria-label={title}>
        {ROLES.map(([id, name]) => (
          <button key={id} aria-pressed={role === id} onClick={() => chooseRole(id)}>
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}
