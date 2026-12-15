import { capitalize } from "./format";

// Same list as the bot's own allergy question
export const ALLERGY_OPTIONS = [
  { label: "Dairy / Milk", value: "milk" },
  { label: "Gluten", value: "gluten" },
  { label: "Peanuts", value: "peanuts" },
  { label: "Tree Nuts", value: "tree nuts" },
  { label: "Egg", value: "egg" },
  { label: "Soy", value: "soy" },
  { label: "None", value: "none" },
];

// Same names the backend uses, looked up by singular: "dairy" is milk, "nuts" are tree nuts
const ALIASES = {
  dairy: "milk",
  lactose: "milk",
  nut: "tree nuts",
  "tree nut": "tree nuts",
  peanut: "peanuts",
  wheat: "gluten",
  soya: "soy",
  soybean: "soy",
};
// The two kinds of nut are often confused, so naming one avoids both
const RELATED = { "tree nuts": "peanuts", peanuts: "tree nuts" };

export const allergenKey = (a) => {
  const word = String(a).trim().toLowerCase();
  const singular = word.endsWith("s") && word.length > 3 ? word.slice(0, -1) : word;
  return ALIASES[singular] || singular;
};

// The dish's listed allergens that the customer avoids
export function findConflicts(listed, avoided) {
  const avoid = new Set(avoided.map(allergenKey).flatMap((k) => (RELATED[k] ? [k, RELATED[k]] : [k])));
  return (listed || []).filter((a) => avoid.has(allergenKey(a)));
}

// Adds a chip for other allergens, such as a saved one that confirming would otherwise drop
export function withExtraOptions(options, others) {
  const known = options.map((o) => o.value);
  const extra = [...new Set(others)].filter((v) => !known.includes(v)).map((v) => ({ label: capitalize(v), value: v }));
  return [...options.filter((o) => o.value !== "none"), ...extra, ...options.filter((o) => o.value === "none")];
}

// "None" and real allergies exclude each other
export function toggleAllergen(chosen, value) {
  if (value === "none") return chosen.includes("none") ? [] : ["none"];
  const rest = chosen.filter((v) => v !== "none");
  return rest.includes(value) ? rest.filter((v) => v !== value) : [...rest, value];
}
