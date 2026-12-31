"use client";

import { type FormEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { type Airplane, call, type Document, type NoticeList, useApi } from "@/lib/api";
import { chooseAirplane } from "@/lib/conversation";
import { paintOf } from "@/lib/paint";
import { airplaneStore } from "@/lib/session";
import { readAirplane } from "@/lib/text";

type Props = {
  open: boolean;
  setOpen: (open: boolean) => void;
  /** In the line of the page, not on top of the drawing. */
  flow?: boolean;
  /** Runs after another airplane was chosen. */
  onChange?: () => void;
};

export const WRONG_FORM =
  "Please write the model like 172R and the serial number like 17280500.";

export function AirplanePicker({ open, setOpen, flow, onChange }: Props) {
  const airplane = airplaneStore.useValue();
  const box = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  const samples = useApi<Airplane[]>("/api/airplanes", "technician").data ?? [];
  // Only for the list of known models under the field.
  const documents = useApi<Document[]>(open ? "/api/documents" : null, "technician").data;
  const models = new Set(documents?.flatMap((d) => d.airplanes ?? []).map((a) => a.split(" ")[0]));
  models.delete("every");

  // Next.js keeps a page alive when the user leaves it. The menu must not be open afterwards.
  useLayoutEffect(() => () => setOpen(false), [setOpen]);

  useEffect(() => {
    if (!open) return;
    const press = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    const key = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      box.current?.querySelector<HTMLElement>("[aria-expanded]")?.focus();
    };
    addEventListener("pointerdown", press);
    addEventListener("keydown", key);
    return () => {
      removeEventListener("pointerdown", press);
      removeEventListener("keydown", key);
    };
  }, [open, setOpen]);

  /** A wrong number stays in the form, with the message of the API under it. */
  const choose = async (next: Airplane) => {
    setError("");
    setChecking(true);
    try {
      const path = `/api/airplanes/${next.model}/${next.serial}/notices`;
      const list: NoticeList = await (await call(path, "technician")).json();
      if (!list.notices.length) {
        const reason = list.hint ?? `None of the notices names a ${next.model} with this number.`;
        throw new Error(`${reason} It does not mean that no rule exists.`);
      }
      chooseAirplane(next);
      setOpen(false);
      box.current?.querySelector<HTMLElement>("[aria-expanded]")?.focus({ preventScroll: true });
      onChange?.();
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      setChecking(false);
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const [model, serial] = [String(form.get("model")), String(form.get("serial"))];
    if (!model.trim() || !serial.trim()) return setError("Please fill in both fields.");
    const next = readAirplane(model, serial);
    if (next) void choose(next);
    else setError(WRONG_FORM);
  };

  return (
    <div className={`pick ${flow ? "flow" : ""}`} ref={box}>
      <p>Your airplane</p>
      <button type="button" className="chosen" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Name airplane={airplane} />
        <u>Change</u>
      </button>
      {open && (
        <div className="menu">
          <form noValidate onSubmit={submit}>
            <h3>Type your airplane</h3>
            <label>
              Model
              <input name="model" list="models" autoComplete="off" autoFocus maxLength={8} />
            </label>
            <label>
              Serial number
              <input name="serial" autoComplete="off" maxLength={14} />
            </label>
            <p className="hint">
              For example 172R and 17281573. Both are on the data plate of the airplane.
            </p>
            <p className="err" role="alert">
              {error}
            </p>
            <button className="btn" disabled={checking}>
              {checking ? "Checking" : "Use this airplane"}
            </button>
            <datalist id="models">
              {[...models].sort().map((model) => (
                <option key={model} value={model} />
              ))}
            </datalist>
          </form>
          {samples.length > 0 && <h3>Or try a sample</h3>}
          <ul>
            {samples.map((sample) => (
              <li key={sample.serial}>
                <button
                  type="button"
                  aria-pressed={
                    sample.serial === airplane.serial && sample.model === airplane.model
                  }
                  onClick={() => choose(sample)}
                >
                  <Name airplane={sample} />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** The tail in the paint of the airplane, with its model and number. */
function Name({ airplane }: { airplane: Airplane }) {
  const paint = paintOf(airplane.serial);
  return (
    <>
      <svg viewBox="0 0 30 26" aria-hidden="true">
        <path d="M2 25 L15 2 H25 L28 25Z" fill="#fff" stroke="#1b2418" strokeWidth="1.5" />
        <path d="M8.6 13.4 L12 7.4 H25.8 L26.5 13.4Z" fill={paint.main} />
        <path d="M7 16.3 L8.6 13.4 H26.5 L26.9 16.3Z" fill={paint.stripe} />
      </svg>
      <span>
        <b>Cessna {airplane.model}</b>
        <small>Serial number {airplane.serial}</small>
      </span>
    </>
  );
}
