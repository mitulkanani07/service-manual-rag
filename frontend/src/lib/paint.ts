/** The paint of the airplane in the drawing. Only for the look: nobody knows the real one. */
export type Paint = { main: string; stripe: string };

const SAMPLES: Record<string, Paint> = {
  "17280500": { main: "#1f4e8c", stripe: "#e9a21b" },
  "17281450": { main: "#8c2f39", stripe: "#c9b27c" },
  "172S9500": { main: "#2b2f36", stripe: "#7fa3b8" },
  "17273000": { main: "#8a4a1c", stripe: "#e3a33c" },
};

export const paintOf = (serial: string) =>
  SAMPLES[serial] ?? { main: "#1d5a5e", stripe: "#e0a63a" };
