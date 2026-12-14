// Indian-style diet marker (square with dot) in a tinted pill: sage for veg, brick red for non-veg, amber for egg
const STYLES = {
  veg: { pill: "bg-sage-tint text-on-sage-tint", border: "border-sage", dot: "bg-sage", label: "VEG" },
  vegan: { pill: "bg-sage-tint text-on-sage-tint", border: "border-sage", dot: "bg-sage", label: "VEGAN" },
  "non-veg": { pill: "bg-brick-red-tint text-on-brick-red-tint", border: "border-brick-red", dot: "bg-brick-red", label: "NON-VEG" },
  egg: { pill: "bg-amber-tint text-on-amber-tint", border: "border-amber", dot: "bg-amber", label: "EGG" },
};

export default function DietBadge({ type }) {
  const key = String(type || "").toLowerCase().replace(/[_\s]/g, "-");
  const s = STYLES[key];
  if (!s) return null;
  return (
    <span className={`inline-flex items-center gap-xs px-sm py-xs rounded-full shrink-0 ${s.pill}`}>
      <span className={`w-2.5 h-2.5 rounded-[2px] border ${s.border} flex items-center justify-center`}>
        <span className={`w-1.5 h-1.5 rounded-full ${s.dot}`} />
      </span>
      <span className="font-label text-label-sm">{s.label}</span>
    </span>
  );
}
