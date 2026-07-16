import { useEffect, useRef, useState } from "react"
import { BookOpen, Loader2, NotebookPen, ChevronLeft } from "lucide-react"
import { SectionShell } from "@/components/section-shell"
import { ClassSelect } from "@/components/class-select"
import { readingApi } from "@/lib/api/reading"
import { notebooksApi } from "@/lib/api/notebooks"
import { renderFormattedAnswer } from "@/lib/format"
import type { AuthSession, SubjectInfo, ReadingResponse } from "@/lib/types"
import { classLabel } from "@/lib/class-labels"
import { getQueryParam, setQueryParam } from "@/lib/url-state"
import { Skeleton } from "@/components/ui/skeleton"

export function ReadingView({
  session, onOpenMobileMenu, onOpenSettings, onLogout,
}: {
  session: AuthSession
  onOpenMobileMenu: () => void
  onOpenSettings: (tab: "profile" | "security") => void
  onLogout: () => void
}) {
  const [subjects, setSubjects] = useState<SubjectInfo[]>([])
  const [loadingList, setLoadingList] = useState(true)
  const [book, setBook] = useState<ReadingResponse | null>(null)
  const [loadingBook, setLoadingBook] = useState(false)
  const [noteMsg, setNoteMsg] = useState("")

  const isStaff = session.user.role === "super_admin" || session.user.role === "teacher"

  // Staff (teacher/admin) pick a class first — a dedicated, prominent
  // selection screen (same component students use) — then see only that
  // class's books. Students never see this step: the backend already scopes
  // their subjects to their own class.
  // Both the chosen class and the currently-open book are mirrored into the
  // URL (?class=&book=) so a reload restores exactly this screen instead of
  // resetting to the book list.
  const [selectedClass, setSelectedClass] = useState<string | null>(() => getQueryParam("class"))

  // Guards against stale responses overwriting newer state when the class
  // filter or the open book changes again before the previous fetch resolves.
  const subjectsSeq = useRef(0)
  const openSeq = useRef(0)

  useEffect(() => {
    if (isStaff && !selectedClass) return
    const seq = ++subjectsSeq.current
    ;(async () => {
      setLoadingList(true)
      try {
        const { subjects: fetched } = await readingApi.subjects(isStaff ? selectedClass : undefined)
        if (subjectsSeq.current === seq) setSubjects(fetched)
      } catch { /* */ }
      finally { if (subjectsSeq.current === seq) setLoadingList(false) }
    })()
  }, [isStaff, selectedClass])

  // Restore the open book from the URL on mount (once, independent of the
  // subjects list — we only need the book_id, not the list card).
  useEffect(() => {
    const bookId = getQueryParam("book")
    if (bookId) open(bookId)
  }, [])

  function pickClass(value: string) {
    setSelectedClass(value)
    setQueryParam("class", value)
  }

  function changeClass() {
    setSelectedClass(null); setSubjects([])
    setQueryParam("class", null)
  }

  async function open(bookId: string) {
    const seq = ++openSeq.current
    setLoadingBook(true); setBook(null)
    setQueryParam("book", bookId)
    try {
      const fetched = await readingApi.read(bookId)
      if (openSeq.current === seq) setBook(fetched)
    } catch {
      if (openSeq.current === seq) setQueryParam("book", null)
    } finally {
      if (openSeq.current === seq) setLoadingBook(false)
    }
  }

  function closeBook() {
    setBook(null)
    setQueryParam("book", null)
  }

  async function addSelectionToNote() {
    const sel = window.getSelection?.()?.toString().trim()
    if (!sel || !book) { setNoteMsg("আগে কিছু লেখা সিলেক্ট করো।"); setTimeout(() => setNoteMsg(""), 2500); return }
    try {
      await notebooksApi.create({ subject: book.subject, content: sel, source_type: "reading", book_id: book.book_id })
      setNoteMsg("✓ নোটে যোগ হয়েছে")
    } catch { setNoteMsg("যোগ করা যায়নি") }
    setTimeout(() => setNoteMsg(""), 2500)
  }

  const showingClassPicker = isStaff && !selectedClass && !book

  return (
    <SectionShell
      title={book ? book.subject : "বই পড়া"}
      subtitle={book ? classLabel(book.class_name) : showingClassPicker ? "একটা শ্রেণি বেছে নাও" : "তোমার শ্রেণির বই"}
      icon={<BookOpen className="size-5" />}
      session={session} onOpenMobileMenu={onOpenMobileMenu} onOpenSettings={onOpenSettings} onLogout={onLogout}
      headerExtra={book ? (
        <button onClick={closeBook} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3.5 py-2 text-sm font-medium transition hover:bg-accent">
          <ChevronLeft className="size-4" /> বইয়ের তালিকা
        </button>
      ) : isStaff && selectedClass ? (
        <button onClick={changeClass} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3.5 py-2 text-sm font-medium transition hover:bg-accent">
          <ChevronLeft className="size-4" /> শ্রেণি বদলাও
        </button>
      ) : undefined}
    >
      {showingClassPicker ? (
        <div className="mx-auto w-full max-w-2xl py-6">
          <ClassSelect variant="compact" current={null} onSelect={pickClass} />
        </div>
      ) : !book ? (
        <div className="mx-auto w-full max-w-6xl">
          {loadingList ? (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {Array.from({ length: 6 }).map((_, i) => (
                <div key={i} className="overflow-hidden rounded-2xl border border-border bg-card">
                  <Skeleton className="h-28 w-full rounded-none" />
                  <div className="space-y-2 p-4">
                    <Skeleton className="h-4 w-3/4" />
                    <Skeleton className="h-3 w-1/2" />
                  </div>
                </div>
              ))}
            </div>
          ) : subjects.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-border bg-card/50 p-12 text-center">
              <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-primary/10 text-primary"><BookOpen className="size-7" /></span>
              <p className="mt-4 text-base font-semibold">এখনো কোনো বই যোগ করা হয়নি</p>
              <p className="mt-1.5 text-sm text-muted-foreground">তোমার শ্রেণির বই যোগ হলে এখানে দেখা যাবে।</p>
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {subjects.map((s) => <BookCard key={s.book_id} subject={s} onOpen={open} />)}
            </div>
          )}
        </div>
      ) : loadingBook ? (
        <div className="grid place-items-center py-20 text-muted-foreground"><Loader2 className="size-6 animate-spin" /></div>
      ) : (
        <div className="mx-auto grid w-full max-w-6xl gap-6 lg:grid-cols-[240px_minmax(0,1fr)]">
          <aside className="hidden lg:block">
            <div className="sticky top-0 rounded-2xl border border-border bg-card p-3.5 shadow-sm">
              <p className="mb-2.5 px-1 text-[11px] font-bold uppercase tracking-wide text-muted-foreground">সূচিপত্র</p>
              <div className="max-h-[72vh] space-y-0.5 overflow-y-auto">
                {(book.chapters || []).length === 0 ? (
                  <p className="px-1 text-xs text-muted-foreground">অধ্যায় পাওয়া যায়নি।</p>
                ) : (book.chapters || []).map((c, i) => (
                  <div key={i} className="flex items-start gap-2 rounded-lg px-2 py-1.5 text-xs text-muted-foreground transition hover:bg-accent/50 hover:text-foreground">
                    <span className="mt-px grid size-4 shrink-0 place-items-center rounded-full bg-muted text-[9px] font-bold text-foreground/70">{i + 1}</span>
                    <span className="min-w-0 leading-snug">{c}</span>
                  </div>
                ))}
              </div>
            </div>
          </aside>
          <div className="relative">
            <article className="answer-prose rounded-2xl border border-border bg-card p-5 text-[15px] leading-relaxed shadow-sm sm:p-7">
              {renderFormattedAnswer(book.content)}
            </article>
            {/* sticky, not fixed: the scroll container (SectionShell) has a CSS
                transform for a GPU-repaint fix, which makes it the containing
                block for `fixed` descendants — so a `fixed` button here would
                scroll away with the content instead of staying put. */}
            <div className="sticky bottom-6 z-10 ml-auto w-fit">
              <button onClick={addSelectionToNote}
                className="inline-flex items-center gap-2 rounded-full bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground shadow-lg transition hover:scale-105 hover:opacity-95">
                <NotebookPen className="size-4" /> {noteMsg || "নোটে যোগ করো"}
              </button>
            </div>
          </div>
        </div>
      )}
    </SectionShell>
  )
}

// "Book cover" style card — no actual cover images are stored, so a
// gradient block with the subject's initial stands in for one, matching the
// library-grid look without inventing artwork we don't have.
function BookCard({ subject, onOpen }: { subject: SubjectInfo; onOpen: (bookId: string) => void }) {
  return (
    <button onClick={() => onOpen(subject.book_id)}
      className="group flex flex-col overflow-hidden rounded-2xl border border-border bg-card text-left shadow-sm transition hover:-translate-y-1 hover:border-primary/60 hover:shadow-lg">
      <span className="relative flex h-28 items-center justify-center bg-gradient-to-br from-primary to-primary/70">
        <BookOpen className="size-9 text-primary-foreground/90 transition group-hover:scale-110" />
      </span>
      <div className="p-4">
        <p className="truncate font-semibold text-foreground">{subject.subject}</p>
        <p className="mt-0.5 flex items-center gap-1 truncate text-xs font-medium text-primary">
          পড়া শুরু করো <ChevronLeft className="size-3 rotate-180 transition group-hover:translate-x-0.5" />
        </p>
      </div>
    </button>
  )
}
