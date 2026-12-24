import type { Diet, ProfileFields as Fields } from "../lib/api";
import { ALLERGENS, DIETS, FoodMark } from "./FoodMark";

const CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
const chip =
  "border-line bg-ticket has-checked:border-leaf has-checked:bg-leaf-pale flex min-h-10 cursor-pointer items-center gap-2 rounded-md border px-3 has-focus-visible:outline-2 has-focus-visible:outline-leaf";

export const NEW_PROFILE: Fields = {
  name: "",
  city: "Bengaluru",
  address: "",
  diet: "veg",
  allergens: [],
  budget: 500,
};

export type Eating = Pick<Fields, "diet" | "allergens">;

/** What one person eats. Also used by friends in a group order. */
export function DietFields(props: { value: Eating; onChange: (value: Eating) => void }) {
  const { diet: chosen, allergens } = props.value;
  const set = (change: Partial<Eating>) => props.onChange({ diet: chosen, allergens, ...change });

  function toggle(allergen: string) {
    const without = allergens.filter((a) => a !== allergen);
    set({ allergens: without.length < allergens.length ? without : [...without, allergen] });
  }

  return (
    <>
      <fieldset>
        <legend className="mb-1.5 font-semibold">What do you eat?</legend>
        <div className="flex flex-wrap gap-2">
          {Object.entries(DIETS).map(([diet, label]) => (
            <label key={diet} className={chip}>
              <input
                type="radio"
                name="diet"
                className="sr-only"
                checked={chosen === diet}
                onChange={() => set({ diet: diet as Diet })}
              />
              <FoodMark diet={diet as Diet} />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="mb-1.5 font-semibold">Any allergies?</legend>
        <div className="flex flex-wrap gap-2">
          {Object.entries(ALLERGENS).map(([allergen, label]) => (
            <label key={allergen} className={chip}>
              <input
                type="checkbox"
                className="accent-leaf size-4 outline-none"
                checked={allergens.includes(allergen)}
                onChange={() => toggle(allergen)}
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
    </>
  );
}

/** Used to sign up and to edit the profile. */
export function ProfileFields(props: { value: Fields; onChange: (value: Fields) => void }) {
  const { value } = props;
  const set = (change: Partial<Fields>) => props.onChange({ ...value, ...change });
  return (
    <>
      <DietFields value={value} onChange={set} />
      <label className="block">
        <span className="font-semibold">Name</span>
        <input
          className="field mt-1"
          autoComplete="name"
          required
          value={value.name}
          onChange={(e) => set({ name: e.target.value })}
        />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block">
          <span className="font-semibold">City</span>
          <select
            className="field mt-1"
            value={value.city}
            onChange={(e) => set({ city: e.target.value })}
          >
            {CITIES.map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="font-semibold">Usual budget for an order (₹)</span>
          <input
            className="field mt-1"
            type="number"
            min={1}
            max={100000}
            required
            value={value.budget || ""}
            onChange={(e) => set({ budget: Number(e.target.value) })}
          />
        </label>
      </div>
      <label className="block">
        <span className="font-semibold">Delivery address</span>
        <input
          className="field mt-1"
          autoComplete="street-address"
          required
          value={value.address}
          onChange={(e) => set({ address: e.target.value })}
        />
      </label>
    </>
  );
}
