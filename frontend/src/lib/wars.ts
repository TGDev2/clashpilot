/** A hero window of the plan, UTC epochs in seconds: no hero upgrade runs in `[start, end)`. */
export type HeroWindow = { start: number; end: number };

/**
 * Until when the heroes stay kept for a war at `now`: the end of the window in progress or of the
 * next one, carried on through the windows that start before it ends (league rounds follow each
 * other). `null` when every window is over.
 */
export function heroesReservedUntil(windows: readonly HeroWindow[], now: number): number | null {
  const coming = windows.filter((window) => window.end > now).sort((a, b) => a.start - b.start);
  const first = coming[0];
  if (first === undefined) {
    return null;
  }
  let until = first.end;
  for (const window of coming.slice(1)) {
    if (window.start > until) {
      break;
    }
    until = Math.max(until, window.end);
  }
  return until;
}
