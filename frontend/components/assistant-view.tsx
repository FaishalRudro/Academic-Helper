import { useEffect, useMemo, useState } from "react"
import { Sparkles, Loader2, TrendingUp, Lightbulb } from "lucide-react"
import { SectionShell } from "@/components/section-shell"
import { assistantApi } from "@/lib/api/assistant"
import type { AuthSession, WeaknessItem, Recommendation } from "@/lib/types"
import { cn } from "@/lib/utils"

const LEVEL: Record<string, { label: string; bar: string; chip: string; ring: string }> = {
  weak: { label: "দুর্বল", bar: "bg-destructive", chip: "bg-destructive/10 text-destructive", ring: "stroke-destructive" },
  ok: { label: "মোটামুটি", bar: "bg-warning", chip: "bg-warning/10 text-warning", ring: "stroke-warning" },
  strong: { label: "ভালো", bar: "bg-success", chip: "bg-success/10 text-success", ring: "stroke-success" },
}

function levelFor(percent: number): "weak" | "ok" | "strong" {
  return percent < 50 ? "weak" : percent < 75 ? "ok" : "strong"
}

/** Small circular progress ring — pure presentation, no external chart lib. */
function StatRing({ percent, label, ringClass }: { percent: number; label: string; ringClass: string }) {
  const r = 30
  const c = 2 * Math.PI * r
  const offset = c - (Math.min(100, Math.max(0, percent)) / 100) * c
  return (
    <div className="flex flex-col items-center gap-2">
      <div className="relative grid size-[76px] place-items-center">
        <svg viewBox="0 0 72 72" className="size-[76px] -rotate-90">
          <circle cx="36" cy="36" r={r} fill="none" strokeWidth="6" className="stroke-muted" />
          <circle
            cx="36" cy="36" r={r} fill="none" strokeWidth="6" strokeLinecap="round"
            strokeDasharray={c} strokeDashoffset={offset}
            className={cn("transition-all duration-700", ringClass)}
          />
        </svg>
        <span className="absolute text-base font-bold text-foreground">{Math.round(percent)}%</span>
      </div>
      <span className="max-w-[90px] truncate text-center text-xs font-medium text-muted-foreground">{label}</span>
    </div>
  )
}

export function AssistantView({
  session, onOpenMobileMenu, onOpenSettings, onLogout, onPracticeChapter,
}: {
  session: AuthSession
  onOpenMobileMenu: () => void
  onOpenSettings: (tab: "profile" | "security") => void
  onLogout: () => void
  onPracticeChapter?: (subject: string, chapter?: string | null) => void
}) {
  const [items, setItems] = useState<WeaknessItem[]>([])
  const [recs, setRecs] = useState<Recommendation[]>([])
  const [message, setMessage] = useState("")
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    (async () => {
      setLoading(true)
      try {
        const [w, r] = await Promise.all([assistantApi.weakness(), assistantApi.recommendations(5)])
        setItems(w.items); setRecs(r.recommendations); setMessage(r.message || "")
      } catch { /* ignore */ }
      finally { setLoading(false) }
    })()
  }, [])

  // Per-subject average, purely derived from the same weakness items already
  // fetched — drives the top stat-ring row (no extra API call).
  const subjectStats = useMemo(() => {
    const bySubject = new Map<string, { total: number; count: number }>()
    for (const it of items) {
      const cur = bySubject.get(it.subject) || { total: 0, count: 0 }
      cur.total += it.percent; cur.count += 1
      bySubject.set(it.subject, cur)
    }
    return Array.from(bySubject.entries()).map(([subject, { total, count }]) => ({
      subject, percent: Math.round(total / count),
    }))
  }, [items])

  return (
    <SectionShell
      title="আমার সহায়ক" subtitle="তোমার দুর্বল জায়গা অনুযায়ী পরামর্শ" icon={<Sparkles className="size-5" />}
      session={session} onOpenMobileMenu={onOpenMobileMenu} onOpenSettings={onOpenSettings} onLogout={onLogout}
    >
      <div className="mx-auto w-full max-w-6xl space-y-6">
        {loading ? (
          <div className="grid place-items-center py-20 text-muted-foreground"><Loader2 className="size-6 animate-spin" /></div>
        ) : items.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-border bg-card/50 p-12 text-center">
            <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-primary/10 text-primary"><TrendingUp className="size-7" /></span>
            <p className="mt-4 text-base font-semibold text-foreground">এখনো যথেষ্ট তথ্য নেই</p>
            <p className="mt-1.5 text-sm text-muted-foreground">{message || "কিছু চ্যাপ্টারে পরীক্ষা দিলে তোমার দুর্বল জায়গা বুঝে সাহায্য করতে পারব।"}</p>
          </div>
        ) : (
          <>
            {/* Subject-wise completion rings — a quick-glance summary row,
                like a dashboard's top stat cards. */}
            {subjectStats.length > 0 && (
              <div className="rounded-2xl border border-border bg-card p-5 shadow-sm">
                <h2 className="mb-4 text-sm font-bold text-foreground">বিষয়ভিত্তিক গড় দক্ষতা</h2>
                <div className="flex flex-wrap justify-around gap-4">
                  {subjectStats.map((s) => (
                    <StatRing key={s.subject} percent={s.percent} label={s.subject} ringClass={LEVEL[levelFor(s.percent)].ring} />
                  ))}
                </div>
              </div>
            )}

            {recs.length > 0 && (
              <div className="overflow-hidden rounded-2xl border border-primary/20 bg-primary/[0.04] p-5 shadow-sm">
                <h2 className="mb-3 flex items-center gap-2 text-sm font-bold text-foreground">
                  <Lightbulb className="size-4 text-primary" /> এখন যা অনুশীলন করা উচিত
                </h2>
                <div className="space-y-2">
                  {recs.map((r, i) => (
                    <div key={i} className="flex items-center gap-3 rounded-xl border border-border bg-card p-3">
                      <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold", LEVEL[r.level]?.chip || "bg-muted")}>{r.percent}%</span>
                      <p className="min-w-0 flex-1 truncate text-sm text-foreground">{r.message}</p>
                      {onPracticeChapter && (
                        <button onClick={() => onPracticeChapter(r.subject, r.chapter)}
                          className="shrink-0 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90">
                          অনুশীলন
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div>
              <h2 className="mb-3 text-sm font-bold text-foreground">তোমার অগ্রগতি (চ্যাপ্টার অনুযায়ী)</h2>
              <div className="grid gap-3 sm:grid-cols-2">
                {items.map((it, i) => (
                  <div key={i} className="rounded-2xl border border-border bg-card p-4 shadow-sm transition hover:shadow-md">
                    <div className="mb-2 flex items-center gap-2">
                      <span className="truncate text-sm font-semibold text-foreground">{it.chapter || it.subject}</span>
                      <span className={cn("ml-auto shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold", LEVEL[it.level]?.chip || "bg-muted")}>{LEVEL[it.level]?.label || it.level}</span>
                    </div>
                    <p className="mb-2 text-xs text-muted-foreground">{it.subject}</p>
                    <div className="h-2 overflow-hidden rounded-full bg-muted">
                      <div className={cn("h-full rounded-full", LEVEL[it.level]?.bar || "bg-primary")} style={{ width: `${it.percent}%` }} />
                    </div>
                    <p className="mt-1.5 text-[11px] text-muted-foreground">গড় {it.percent}% · {it.attempts} বার পরীক্ষা</p>
                  </div>
                ))}
              </div>
            </div>
          </>
        )}
      </div>
    </SectionShell>
  )
}
