/**
 * Friendly display labels for internal class values (mirror of the backend
 * app/core/class_labels.py). Display-only — the list of real classes always
 * comes from the /classes endpoint. Unknown values fall back to a readable form
 * so newly-ingested classes render without a code change.
 */
const BN: Record<string, string> = {
  Class6: "ষষ্ঠ শ্রেণি",
  Class7: "সপ্তম শ্রেণি",
  Class8: "অষ্টম শ্রেণি",
  Class9: "নবম শ্রেণি",
  Class10: "দশম শ্রেণি",
  "Class9-10": "নবম-দশম শ্রেণি",
  Class11: "একাদশ শ্রেণি",
  Class12: "দ্বাদশ শ্রেণি",
  "Class11-12": "একাদশ-দ্বাদশ শ্রেণি",
}

const EN: Record<string, string> = {
  Class6: "Class 6",
  Class7: "Class 7",
  Class8: "Class 8",
  Class9: "Class 9",
  Class10: "Class 10",
  "Class9-10": "Class 9-10",
  Class11: "Class 11",
  Class12: "Class 12",
  "Class11-12": "Class 11-12",
}

function fallback(value: string): string {
  const v = value.trim()
  if (v.toLowerCase().startsWith("class")) return `Class ${v.slice(5).trim()}`.trim()
  return v
}

export function classLabel(value?: string | null, language: "bn" | "en" = "bn"): string {
  if (!value) return ""
  const table = language === "bn" ? BN : EN
  return table[value] || fallback(value)
}

/**
 * Groups items by their class_name, in the order classes naturally sort
 * (matching the /classes endpoint's ordering used elsewhere in the app, e.g.
 * the ScopeBar class filter). Items with no class_name are grouped last under
 * an empty key. Used by staff (teacher/admin) views — students only ever see
 * their own single class, so grouping doesn't apply to them.
 */
export function groupByClassName<T>(items: T[], getClassName: (item: T) => string | null | undefined) {
  const groups = new Map<string, T[]>()
  for (const item of items) {
    const key = getClassName(item) || ""
    const list = groups.get(key)
    if (list) list.push(item)
    else groups.set(key, [item])
  }
  return Array.from(groups.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([classValue, groupItems]) => ({ classValue, items: groupItems }))
}
