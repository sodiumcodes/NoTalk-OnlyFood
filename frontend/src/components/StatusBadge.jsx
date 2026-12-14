// Order lifecycle pill used in My Orders
const STYLES = {
  placed: "bg-terracotta-tint text-on-terracotta-tint",
  preparing: "bg-amber-tint text-on-amber-tint",
  ready: "bg-sage-tint text-on-sage-tint",
  completed: "bg-surface-warm text-taupe-accessible",
  cancelled: "bg-brick-red-tint text-on-brick-red-tint",
};

export default function StatusBadge({ status }) {
  if (!status) return null;
  const key = String(status).toLowerCase();
  return (
    <span className={`px-md py-xs rounded-full font-label text-label-sm capitalize shrink-0 ${STYLES[key] || STYLES.completed}`}>
      {key}
    </span>
  );
}
