import { describe, expect, it } from "vitest";
import { byPerson, codeFromLink } from "./group";

const item = (friend: number | null, dish: string) => ({ friend, dish });

describe("byPerson", () => {
  it("shows the host first and then each friend by name", () => {
    const items = [item(2, "a"), item(null, "b"), item(1, "c"), item(2, "d")];
    const people = byPerson(items, { 1: "Ravi", 2: "Meera" });
    expect(people.map((p) => [p.person, p.items.map((i) => i.dish)])).toEqual([
      ["You", ["b"]],
      ["Ravi", ["c"]],
      ["Meera", ["a", "d"]],
    ]);
  });

  it("still separates the dishes when a name is not known", () => {
    expect(byPerson([item(3, "a")], {}).map((p) => p.person)).toEqual(["Friend 3"]);
  });
});

describe("codeFromLink", () => {
  it("accepts only a real code, because it becomes part of an address", () => {
    const code = "0123456789abcdef".repeat(2);
    expect(codeFromLink(`#group=${code}`)).toBe(code);
    expect(codeFromLink("#group=../profile")).toBeNull();
    expect(codeFromLink("")).toBeNull();
  });
});
