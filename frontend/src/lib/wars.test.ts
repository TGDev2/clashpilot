import { heroesReservedUntil } from "./wars";

const NOW = 1_800_000_000;
const DAY = 86_400;

describe("heroesReservedUntil", () => {
  it("is null without a window or when every window is over", () => {
    expect(heroesReservedUntil([], NOW)).toBeNull();
    expect(heroesReservedUntil([{ start: NOW - 2 * DAY, end: NOW }], NOW)).toBeNull();
  });

  it("gives the end of the window in progress", () => {
    expect(heroesReservedUntil([{ start: NOW - DAY, end: NOW + DAY }], NOW)).toBe(NOW + DAY);
  });

  it("gives the end of the next window when none is in progress", () => {
    const windows = [
      { start: NOW + 5 * DAY, end: NOW + 6 * DAY },
      { start: NOW + 2 * DAY, end: NOW + 3 * DAY },
    ];
    expect(heroesReservedUntil(windows, NOW)).toBe(NOW + 3 * DAY);
  });

  it("carries on through the windows that follow without a gap", () => {
    const windows = [
      { start: NOW - DAY, end: NOW + DAY },
      { start: NOW + DAY, end: NOW + 2 * DAY },
      { start: NOW + DAY / 2, end: NOW + DAY + 1 },
      { start: NOW + 2 * DAY + 1, end: NOW + 4 * DAY },
    ];
    expect(heroesReservedUntil(windows, NOW)).toBe(NOW + 2 * DAY);
  });
});
