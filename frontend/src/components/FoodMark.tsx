import type { Diet } from "../lib/api";

export const DIETS: Record<Diet, string> = {
  veg: "Vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
  nonveg: "Non-vegetarian",
};

export const ALLERGENS = {
  dairy: "Dairy",
  egg: "Egg",
  gluten: "Gluten",
  peanut: "Peanut",
  shellfish: "Shellfish",
  soy: "Soy",
  tree_nut: "Tree nut",
};

/** The mark that every food packet in India carries: green dot for veg, red triangle for non-veg. */
export function FoodMark({ diet }: { diet: Diet }) {
  const veg = diet === "veg" || diet === "jain";
  const colour = veg ? "text-leaf" : "text-mirch";
  return (
    <svg viewBox="0 0 16 16" className={`size-4 shrink-0 ${colour}`} aria-hidden>
      <rect x="1" y="1" width="14" height="14" fill="#fff" stroke="currentColor" strokeWidth="1.6" />
      {veg ? (
        <circle cx="8" cy="8" r="3.4" fill="currentColor" />
      ) : (
        <path d="M8 4.2 12 11.4H4z" fill="currentColor" />
      )}
    </svg>
  );
}
