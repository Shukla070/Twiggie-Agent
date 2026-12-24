/** Helpers for group orders. */

import type { HostGroup } from "./api";

export type Names = Record<number, string>;

const LINK = /^#group=([0-9a-f]{32})$/;

/** The part after # never leaves the browser, so the secret is not in the page request. */
export const codeFromLink = (hash: string): string | null => LINK.exec(hash)?.[1] ?? null;

export const linkFor = (code: string) => `${location.origin}/#group=${code}`;

export const namesIn = (group: HostGroup | undefined): Names =>
  Object.fromEntries((group?.friends ?? []).map((friend) => [friend.number, friend.name]));

/** The dishes of the host first, then those of each friend. */
export function byPerson<T extends { friend: number | null }>(items: T[], names: Names) {
  const numbers = [...new Set(items.map((item) => item.friend ?? 0))].sort((a, b) => a - b);
  return numbers.map((number) => ({
    number,
    person: number === 0 ? "You" : (names[number] ?? `Friend ${number}`),
    items: items.filter((item) => (item.friend ?? 0) === number),
  }));
}
