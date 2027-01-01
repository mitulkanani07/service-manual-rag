"use client";

import { useState } from "react";
import { sendJson } from "@/lib/api";
import { roleStore } from "@/lib/session";

export function Feedback({ runId }: { runId: string }) {
  const [message, setMessage] = useState("");
  const send = (value: 1 | -1) =>
    sendJson(`/api/runs/${runId}/feedback`, roleStore.read(), "POST", { value }).then(
      () => setMessage("Saved. Thank you."),
      (error: Error) => setMessage(error.message),
    );
  return (
    <p className="flex items-center gap-3.5" role="status">
      {message || (
        <>
          Did this help?
          <button className="link" onClick={() => send(1)}>
            Yes
          </button>
          <button className="link" onClick={() => send(-1)}>
            No
          </button>
        </>
      )}
    </p>
  );
}
