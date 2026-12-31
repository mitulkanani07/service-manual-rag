"use client";

import { type Changes, type Role, useApi } from "@/lib/api";
import { day, shortOf } from "@/lib/text";

/** The old and the new rule side by side. */
export function WhatChanged({ code, role }: { code: string; role: Role }) {
  const { data, error } = useApi<Changes>(`/api/notices/${code}/changes`, role);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Loading the old rule</p>;
  return data.old.map((old) => (
    <div className="diff" key={old.doc_code}>
      <p>{old.summary}</p>
      <div>
        <h3>Old rule, until {day(data.new.effective_on, -1)}</h3>
        {old.card && old.title && old.effective_on ? (
          <Side notice={{ card: old.card, title: old.title, effective_on: old.effective_on }} />
        ) : (
          <p>Notice {old.doc_code} is not one of the documents of this demo.</p>
        )}
      </div>
      <div>
        <h3>New rule, since {day(data.new.effective_on)}</h3>
        <Side notice={data.new} />
      </div>
    </div>
  ));
}

function Side({ notice }: { notice: Parameters<typeof shortOf>[0] }) {
  return (
    <>
      <p>{shortOf(notice).todo}</p>
      <ol>
        {notice.card.actions.map((action, i) => (
          <li key={i}>{action.do}</li>
        ))}
      </ol>
    </>
  );
}
