import { useEffect, useRef, useState, useCallback } from "react"
import { NotebookPen, Plus, Trash2, Loader2 } from "lucide-react"
import { SectionShell } from "@/components/section-shell"
import { notebooksApi } from "@/lib/api/notebooks"
import { renderFormattedAnswer } from "@/lib/format"
import { getApiErrorMessage } from "@/lib/http"
import type { AuthSession, Note, NoteSubject } from "@/lib/types"
import { cn } from "@/lib/utils"
import { getQueryParam, setQueryParam } from "@/lib/url-state"

const SOURCE_LABEL: Record<string, string> = { chat: "চ্যাট থেকে", reading: "পড়া থেকে", manual: "নিজের লেখা" }

export function NotebookView({
  session, onOpenMobileMenu, onOpenSettings, onLogout,
}: {
  session: AuthSession
  onOpenMobileMenu: () => void
  onOpenSettings: (tab: "profile" | "security") => void
  onLogout: () => void
}) {
  const [subjects, setSubjects] = useState<NoteSubject[]>([])
  // Persisted in the URL (?subject=) so a reload keeps the same filter active.
  const [active, setActiveState] = useState<string | null>(() => getQueryParam("subject"))
  function setActive(subject: string | null) {
    setActiveState(subject)
    setQueryParam("subject", subject)
  }
  const [notes, setNotes] = useState<Note[]>([])
  const [loading, setLoading] = useState(true)
  const [adding, setAdding] = useState(false)
  const [draft, setDraft] = useState({ subject: "", content: "" })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")

  // Guards against a stale response (from a previous subject filter)
  // overwriting the notes list after the user has already switched filters.
  const refreshSeq = useRef(0)
  const refresh = useCallback(async (subject: string | null) => {
    const seq = ++refreshSeq.current
    setLoading(true)
    try {
      const [subs, list] = await Promise.all([notebooksApi.subjects(), notebooksApi.list(subject)])
      if (refreshSeq.current === seq) { setSubjects(subs.subjects); setNotes(list) }
    } catch (e) { if (refreshSeq.current === seq) setError(getApiErrorMessage(e) || "নোট আনা যায়নি।") }
    finally { if (refreshSeq.current === seq) setLoading(false) }
  }, [])

  useEffect(() => { refresh(active) }, [active, refresh])

  async function addNote() {
    if (!draft.subject.trim() || !draft.content.trim()) return
    setSaving(true); setError("")
    try {
      await notebooksApi.create({ subject: draft.subject.trim(), content: draft.content.trim(), source_type: "manual" })
      setDraft({ subject: "", content: "" }); setAdding(false)
      await refresh(active)
    } catch (e) { setError(getApiErrorMessage(e) || "নোট সংরক্ষণ ব্যর্থ।") }
    finally { setSaving(false) }
  }

  async function del(id: number) {
    setNotes((n) => n.filter((x) => x.id !== id))
    try { await notebooksApi.remove(id); await refresh(active) } catch { await refresh(active) }
  }

  return (
    <SectionShell
      title="আমার নোটবুক" subtitle="বিষয়ভিত্তিক নোট" icon={<NotebookPen className="size-5" />}
      session={session} onOpenMobileMenu={onOpenMobileMenu} onOpenSettings={onOpenSettings} onLogout={onLogout}
      headerExtra={
        <button onClick={() => setAdding((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3.5 py-2 text-sm font-semibold text-primary-foreground transition hover:opacity-90">
          <Plus className="size-4" /> নতুন নোট
        </button>
      }
    >
      <div className="mx-auto w-full max-w-6xl space-y-5">
        {adding && (
          <div className="rounded-2xl border border-border bg-card p-4 shadow-sm space-y-3">
            <input value={draft.subject} onChange={(e) => setDraft({ ...draft, subject: e.target.value })}
              placeholder="বিষয় (যেমন: গণিত)"
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" />
            <textarea value={draft.content} onChange={(e) => setDraft({ ...draft, content: e.target.value })}
              placeholder="নোট লিখো…" rows={4}
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" />
            {error && <p className="text-xs text-destructive">{error}</p>}
            <div className="flex justify-end gap-2">
              <button onClick={() => { setAdding(false); setError("") }} className="rounded-lg px-3 py-1.5 text-sm text-muted-foreground hover:bg-accent">বাতিল</button>
              <button onClick={addNote} disabled={saving || !draft.subject.trim() || !draft.content.trim()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-1.5 text-sm font-semibold text-primary-foreground disabled:opacity-50">
                {saving && <Loader2 className="size-4 animate-spin" />} সংরক্ষণ
              </button>
            </div>
          </div>
        )}

        {subjects.length > 0 && (
          <div className="flex flex-wrap gap-2">
            <button onClick={() => setActive(null)}
              className={cn("rounded-full border px-3 py-1.5 text-xs font-medium", !active ? "border-primary bg-primary/10 text-primary" : "border-border bg-card")}>
              সব ({subjects.reduce((a, s) => a + s.count, 0)})
            </button>
            {subjects.map((s) => (
              <button key={s.subject} onClick={() => setActive(s.subject)}
                className={cn("rounded-full border px-3 py-1.5 text-xs font-medium", active === s.subject ? "border-primary bg-primary/10 text-primary" : "border-border bg-card")}>
                {s.subject} ({s.count})
              </button>
            ))}
          </div>
        )}

        {loading ? (
          <div className="grid place-items-center py-20 text-muted-foreground"><Loader2 className="size-6 animate-spin" /></div>
        ) : notes.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-border bg-card/50 p-12 text-center">
            <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-primary/10 text-primary"><NotebookPen className="size-7" /></span>
            <p className="mt-4 text-base font-semibold text-foreground">এখনো কোনো নোট নেই</p>
            <p className="mt-1.5 text-sm text-muted-foreground">চ্যাট বা পড়ার সময় "নোটে যোগ করো" চাপো, অথবা "নতুন নোট" দিয়ে শুরু করো।</p>
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {notes.map((n) => {
              // Chat-sourced notes (an AI answer the student saved) get a
              // filled accent card, matching how the source-type already
              // distinguishes them — not a made-up variant.
              const isFromChat = n.source_type === "chat"
              return (
                <div key={n.id} className={cn(
                  "group rounded-2xl p-4 shadow-sm transition hover:shadow-md",
                  isFromChat ? "bg-primary text-primary-foreground" : "border border-border bg-card hover:border-primary/40",
                )}>
                  <div className="mb-2 flex items-center gap-2">
                    <span className={cn("rounded-full px-2.5 py-0.5 text-[11px] font-semibold",
                      isFromChat ? "bg-primary-foreground/15" : "bg-primary/10 text-primary")}>{n.subject}</span>
                    {n.chapter && (
                      <span className={cn("rounded-full px-2.5 py-0.5 text-[11px]",
                        isFromChat ? "bg-primary-foreground/10" : "bg-muted text-muted-foreground")}>{n.chapter}</span>
                    )}
                    <span className={cn("text-[11px]", isFromChat ? "text-primary-foreground/70" : "text-muted-foreground")}>
                      {SOURCE_LABEL[n.source_type] || n.source_type}
                    </span>
                    <button onClick={() => del(n.id)}
                      className={cn("ml-auto rounded-lg p-1.5 opacity-0 transition group-hover:opacity-100",
                        isFromChat ? "text-primary-foreground/70 hover:bg-primary-foreground/10" : "text-muted-foreground hover:bg-destructive/10 hover:text-destructive")}
                      aria-label="মুছে ফেলুন">
                      <Trash2 className="size-4" />
                    </button>
                  </div>
                  <div className={cn("answer-prose text-sm leading-relaxed", isFromChat && "[&_*]:!text-primary-foreground")}>
                    {renderFormattedAnswer(n.content)}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </SectionShell>
  )
}
