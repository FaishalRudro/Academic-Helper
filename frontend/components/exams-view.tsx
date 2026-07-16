import { useEffect, useMemo, useRef, useState, useCallback } from "react"
import { GraduationCap, Loader2, Plus, ChevronLeft, Upload, CheckCircle2, XCircle, FileText, ListChecks, PenLine, Sparkles } from "lucide-react"
import { SectionShell } from "@/components/section-shell"
import { ExamBuilder } from "@/components/exam-builder"
import { ClassSelect } from "@/components/class-select"
import { readingApi } from "@/lib/api/reading"
import { examsApi } from "@/lib/api/exams"
import { FormattedContent } from "@/lib/format"
import { getApiErrorMessage } from "@/lib/http"
import type { AuthSession, SubjectInfo, ExamSummary, ExamDetail, ExamResult, ExamResultItem, SuggestedExam } from "@/lib/types"
import { cn } from "@/lib/utils"
import { getQueryParam, setQueryParam } from "@/lib/url-state"

type Mode = "list" | "create" | "take" | "result"

const MCQ_LETTERS = ["ক", "খ", "গ", "ঘ", "ঙ", "চ"]

// Keeps the built prompt comfortably under the backend's 10,000-char limit
// (app/schemas/chat_schema.py) even with the fixed preamble/truncation-note
// text added on top.
const MISTAKES_PROMPT_MAX_CHARS = 8000
const MISTAKES_ITEM_MAX_CHARS = 600  // per question/answer/solution field

function truncate(s: string, max: number): string {
  return s.length > max ? s.slice(0, max) + "…" : s
}

// Builds a single chat prompt out of only the WRONG answers from an exam
// result — sent straight into a fresh chat session so the bot can explain
// exactly what the student got wrong, grounded in the same book content.
// Both per-item and total length are capped — an exam with many long
// written questions could otherwise exceed the backend's char limit and
// fail with a validation error after the chat view has already switched.
function buildMistakesPrompt(result: ExamResult): string {
  const wrong = result.items.filter((it) => it.is_correct === false)
  const preamble = "আমি একটা পরীক্ষায় এই প্রশ্নগুলো ভুল করেছি। প্রতিটা কেন ভুল হলো এবং সঠিক ধারণাটা ব্যাখ্যা করে দাও, যাতে আমি বুঝে শিখতে পারি:\n\n"
  const budget = MISTAKES_PROMPT_MAX_CHARS - preamble.length

  const parts: string[] = []
  let used = 0
  let omitted = 0
  for (let i = 0; i < wrong.length; i++) {
    const it: ExamResultItem = wrong[i]
    const correct = it.type === "mcq" && it.correct_option != null ? it.options[it.correct_option] : null
    const yours = it.type === "mcq" && it.your_choice != null ? it.options[it.your_choice] : (it.your_answer_text || "উত্তর দেওয়া হয়নি")
    const block = [
      `${i + 1}. প্রশ্ন: ${truncate(it.prompt, MISTAKES_ITEM_MAX_CHARS)}`,
      `আমার উত্তর: ${truncate(yours, MISTAKES_ITEM_MAX_CHARS)}`,
      correct ? `সঠিক উত্তর: ${truncate(correct, MISTAKES_ITEM_MAX_CHARS)}` : null,
    ].filter(Boolean).join("\n")
    if (used + block.length + 2 > budget) { omitted = wrong.length - i; break }
    parts.push(block); used += block.length + 2
  }

  const note = omitted > 0 ? `\n\n(…আরও ${omitted}টি ভুল প্রশ্ন বাদ দেওয়া হয়েছে, জায়গার সীমার কারণে)` : ""
  return `${preamble}${parts.join("\n\n")}${note}`
}

export function ExamsView({
  session, onOpenMobileMenu, onOpenSettings, onLogout, onLearnFromMistakes,
  practiceTarget, onPracticeTargetHandled,
}: {
  session: AuthSession
  onOpenMobileMenu: () => void
  onOpenSettings: (tab: "profile" | "security") => void
  onLogout: () => void
  onLearnFromMistakes: (promptText: string) => void
  // Set from "আমার সহায়ক" 's "অনুশীলন" (Practice) button — jump straight into
  // generating a practice exam for this exact subject/chapter instead of
  // making the student re-pick it from scratch.
  practiceTarget?: { subject: string; chapter?: string | null } | null
  onPracticeTargetHandled?: () => void
}) {
  // "take"/"result" need a live exam/attempt in memory (never fetched back
  // from the backend on reload — answers are only synced at submit time), so
  // only "list"/"create" are worth restoring from the URL; those two are.
  const [mode, setMode] = useState<Mode>(() => (getQueryParam("mode") === "create" ? "create" : "list"))
  const [exams, setExams] = useState<ExamSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")

  // Teacher/admin-authored tests suggested for the student's own class —
  // students only; teachers/admins never see suggestions for themselves.
  const [suggestedExams, setSuggestedExams] = useState<SuggestedExam[]>([])

  // create
  const [subjects, setSubjects] = useState<SubjectInfo[]>([])
  const [book, setBook] = useState<SubjectInfo | null>(null)
  const [chapters, setChapters] = useState<string[]>([])
  const [loadingChapters, setLoadingChapters] = useState(false)
  const [chapter, setChapter] = useState("")
  const [numMcq, setNumMcq] = useState(5)
  const [numWritten, setNumWritten] = useState(2)
  const [timeLimit, setTimeLimit] = useState("")
  const [generating, setGenerating] = useState(false)
  const [createTab, setCreateTab] = useState<"ai" | "hybrid">("ai")

  // take
  const [exam, setExam] = useState<ExamDetail | null>(null)
  const [attemptId, setAttemptId] = useState<number | null>(null)
  const [mcqChoices, setMcqChoices] = useState<Record<number, number>>({})
  const [files, setFiles] = useState<Record<number, File>>({})
  const [submitting, setSubmitting] = useState(false)
  // Countdown, when the exam has a time_limit_minutes: deadline is computed
  // once from the attempt's own started_at + limit, so a page reload mid-exam
  // still counts down accurately instead of resetting the clock.
  const [deadline, setDeadline] = useState<number | null>(null)
  const [remainingSec, setRemainingSec] = useState<number | null>(null)
  const autoSubmittedRef = useRef(false)
  // Guards against double-clicking an exam card / start button firing two
  // overlapping startTake() calls (each creating its own attempt server-side
  // and racing to set exam/attemptId state).
  const startingRef = useRef(false)

  // result
  const [result, setResult] = useState<ExamResult | null>(null)
  // True when the current `result` was opened via "already attempted" on a
  // teacher/admin test (a past graded result), not from just now submitting
  // — shown as a banner so it never reads as a fresh, auto-graded attempt.
  const [viewingPastResult, setViewingPastResult] = useState(false)

  const isStaff = session.user.role === "super_admin" || session.user.role === "teacher"

  // Staff (teacher/admin) pick a class first — a dedicated, prominent
  // selection screen — then see only that class's books to pick from.
  // Students never see this step: the backend already scopes their subjects
  // to their own class. Persisted in the URL so a reload restores it.
  const [selectedClass, setSelectedClass] = useState<string | null>(() => getQueryParam("class"))

  // Same idea for the exam LIST itself: staff see their exams scoped to one
  // class at a time instead of every class's exams mixed together.
  const [selectedListClass, setSelectedListClass] = useState<string | null>(() => getQueryParam("listClass"))

  const loadExams = useCallback(async () => {
    setLoading(true)
    try {
      const [mine, suggested] = await Promise.all([
        examsApi.list(),
        isStaff ? Promise.resolve({ exams: [] as SuggestedExam[] }) : examsApi.suggested(),
      ])
      setExams(mine.exams)
      setSuggestedExams(suggested.exams)
    } catch (e) { setError(getApiErrorMessage(e)) }
    finally { setLoading(false) }
  }, [isStaff])
  useEffect(() => { loadExams() }, [loadExams])

  const visibleExams = useMemo(
    () => (isStaff ? exams.filter((e) => e.class_name === selectedListClass) : exams),
    [isStaff, exams, selectedListClass],
  )

  const createSubjectsSeq = useRef(0)
  useEffect(() => {
    if (mode !== "create") return
    if (isStaff && !selectedClass) { setSubjects([]); return }
    const seq = ++createSubjectsSeq.current
    ;(async () => {
      try {
        const { subjects: fetched } = await readingApi.subjects(isStaff ? selectedClass : undefined)
        if (createSubjectsSeq.current === seq) setSubjects(fetched)
      } catch { /* */ }
    })()
  }, [mode, isStaff, selectedClass])

  function openCreate() {
    setMode("create"); setError(""); setBook(null); setChapter(""); setChapters([]); setCreateTab("ai"); setSelectedClass(null)
    // Clear any leftover result/attempt state from a previous exam — dead
    // weight today (this screen can't render it), but defensive against
    // future navigation changes accidentally resurrecting a stale result.
    setResult(null); setExam(null); setAttemptId(null); setViewingPastResult(false); setDeadline(null); setRemainingSec(null)
    setQueryParam("mode", "create"); setQueryParam("class", null); setQueryParam("listClass", null)
  }
  function backToList() {
    setMode("list"); setError("")
    setResult(null); setExam(null); setAttemptId(null); setViewingPastResult(false); setDeadline(null); setRemainingSec(null)
    setQueryParam("mode", null); setQueryParam("class", null)
  }
  function pickCreateClass(value: string) {
    setSelectedClass(value)
    setQueryParam("class", value)
  }
  function pickListClass(value: string) {
    setSelectedListClass(value)
    setQueryParam("listClass", value)
  }
  function changeListClass() {
    setSelectedListClass(null)
    setQueryParam("listClass", null)
  }
  // Guards against a race when the user clicks a different book before the
  // previous one's chapters have loaded — without this, the slower, stale
  // response can overwrite the chapter list with the WRONG book's chapters,
  // which could then get silently baked into a generated exam.
  const pickBookSeq = useRef(0)
  async function pickBook(b: SubjectInfo) {
    const seq = ++pickBookSeq.current
    setBook(b); setChapter(""); setChapters([]); setLoadingChapters(true)
    try {
      const { chapters: fetched } = await readingApi.chapters(b.book_id)
      if (pickBookSeq.current === seq) setChapters(fetched)
    } catch {
      if (pickBookSeq.current === seq) setChapters([])
    } finally {
      if (pickBookSeq.current === seq) setLoadingChapters(false)
    }
  }
  // "আমার সহায়ক" hand-off: opens the create screen and auto-picks the
  // matching book and chapter as each loads, then stops on the AI-create
  // form with them pre-filled — the student still chooses how many
  // questions and whether to set a time limit before generating, rather
  // than an exam appearing with silently-defaulted settings.
  const practiceHandledRef = useRef(false)
  useEffect(() => {
    if (!practiceTarget) { practiceHandledRef.current = false; return }
    if (practiceHandledRef.current) return
    openCreate()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [practiceTarget])

  useEffect(() => {
    if (!practiceTarget || practiceHandledRef.current || book || subjects.length === 0) return
    const wanted = practiceTarget.subject.trim()
    const match = subjects.find((s) => s.subject.trim() === wanted)
      || subjects.find((s) => s.subject.includes(wanted) || wanted.includes(s.subject))
    if (match) pickBook(match)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [practiceTarget, subjects, book])

  useEffect(() => {
    if (!practiceTarget || practiceHandledRef.current || !book || chapter || chapters.length === 0) return
    const wanted = practiceTarget.chapter?.trim()
    const match = (wanted && (chapters.find((c) => c === wanted)
      || chapters.find((c) => c.includes(wanted) || wanted.includes(c)))) || chapters[0]
    setChapter(match)
    // Pre-filled and handed off to the student here — no auto-generate.
    practiceHandledRef.current = true
    onPracticeTargetHandled?.()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [practiceTarget, book, chapters, chapter])

  async function generate() {
    if (!book || !chapter) return
    setGenerating(true); setError("")
    try {
      const r = await examsApi.generate({
        book_id: book.book_id, chapter, subject: book.subject, num_mcq: numMcq, num_written: numWritten,
        time_limit_minutes: timeLimit.trim() ? Number(timeLimit) : null,
      })
      await startTake(r.exam_id)
    } catch (e) { setError(getApiErrorMessage(e) || "প্রশ্ন তৈরি করা যায়নি।") }
    finally { setGenerating(false) }
  }

  async function startTake(examId: number) {
    if (startingRef.current) return  // ignore a double-click/rapid re-tap while a start is already in flight
    startingRef.current = true
    setError("")
    // Clear any previous exam's leftover result/attempt state up front —
    // otherwise, if the start call below fails, a stale result screen from
    // an earlier exam can stay on screen looking like it belongs to this
    // one (was reported as "auto-answered" — it was actually a stale view).
    setResult(null); setExam(null); setAttemptId(null); setDeadline(null); setRemainingSec(null); setViewingPastResult(false)
    try {
      const [detail, att] = await Promise.all([examsApi.get(examId), examsApi.start(examId)])
      setExam(detail); setAttemptId(att.attempt_id); setMcqChoices({}); setFiles({}); setResult(null); setMode("take")
      autoSubmittedRef.current = false
      if (att.time_limit_minutes && att.started_at) {
        setDeadline(new Date(att.started_at).getTime() + att.time_limit_minutes * 60_000)
      } else {
        setDeadline(null); setRemainingSec(null)
      }
      // "take"/"result" aren't restorable from a URL param (see the `mode`
      // state comment) — clear it so a reload during either falls back to
      // the plain exam list instead of a stale "create" screen.
      setQueryParam("mode", null)
    } catch (e) {
      // 409 = teacher/admin exam already graded once — retakes are blocked.
      setError(getApiErrorMessage(e) || "পরীক্ষা শুরু করা যায়নি।")
      setMode("list")
      loadExams()
    } finally {
      startingRef.current = false
    }
  }

  // A teacher/admin-authored test can only be graded once (see backend
  // retake lock) — for one the student has already finished, open the past
  // result directly instead of calling start() (which the backend rejects).
  async function viewPastResult(attemptId: number) {
    setError("")
    try {
      setAttemptId(attemptId)
      setResult(await examsApi.result(attemptId))
      setViewingPastResult(true)
      setMode("result")
    } catch (e) { setError(getApiErrorMessage(e) || "ফলাফল লোড করা যায়নি।") }
  }

  async function submit() {
    if (!exam || !attemptId) return
    setSubmitting(true); setError("")
    try {
      for (const q of exam.questions) {
        if (q.type === "mcq" && mcqChoices[q.id] != null) await examsApi.answerMcq(attemptId, q.id, mcqChoices[q.id])
        if (q.type === "written" && files[q.id]) await examsApi.answerWritten(attemptId, q.id, files[q.id])
      }
      await examsApi.submit(attemptId)
      setResult(await examsApi.result(attemptId))
      setMode("result"); setDeadline(null); setRemainingSec(null); loadExams()
    } catch (e) { setError(getApiErrorMessage(e) || "জমা দেওয়া যায়নি।") }
    finally { setSubmitting(false) }
  }

  // Kept up to date every render so the countdown effect below (which only
  // re-subscribes on [mode, deadline], not on every answer) always calls the
  // CURRENT submit() closure — otherwise auto-submit-on-timeout would grade
  // against a stale snapshot of mcqChoices/files from whenever the timer
  // effect last fired, silently dropping answers made afterward.
  const submitRef = useRef(submit)
  submitRef.current = submit

  // Countdown ticker — recomputes remaining seconds every second while
  // "take"-ing a timed exam, and auto-submits exactly once when it hits zero
  // (whatever's answered so far is graded; unanswered items just score 0).
  useEffect(() => {
    if (mode !== "take" || deadline == null) return
    const tick = () => {
      const secs = Math.max(0, Math.round((deadline - Date.now()) / 1000))
      setRemainingSec(secs)
      if (secs === 0 && !autoSubmittedRef.current) {
        autoSubmittedRef.current = true
        submitRef.current()
      }
    }
    tick()
    const id = setInterval(tick, 1000)
    return () => clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, deadline])

  const answeredCount = exam ? exam.questions.filter((q) =>
    q.type === "mcq" ? mcqChoices[q.id] != null : !!files[q.id]).length : 0

  const header = mode !== "list" ? (
    <button onClick={backToList} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3.5 py-2 text-sm font-medium transition hover:bg-accent">
      <ChevronLeft className="size-4" /> তালিকা
    </button>
  ) : (
    <button onClick={openCreate} className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3.5 py-2 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90">
      <Plus className="size-4" /> নতুন পরীক্ষা
    </button>
  )

  return (
    <SectionShell
      title="পরীক্ষা" subtitle={mode === "take" ? (exam?.title || "") : "অধ্যায়ভিত্তিক পরীক্ষা"} icon={<GraduationCap className="size-5" />}
      session={session} onOpenMobileMenu={onOpenMobileMenu} onOpenSettings={onOpenSettings} onLogout={onLogout} headerExtra={header}
    >
      <div className="mx-auto w-full max-w-5xl space-y-5">
        {error && <p className="rounded-xl border border-destructive/40 bg-destructive/5 px-4 py-2.5 text-sm text-destructive">{error}</p>}

        {mode === "list" && isStaff && !selectedListClass && (
          <div className="mx-auto w-full max-w-2xl py-6">
            <ClassSelect variant="compact" current={null} onSelect={pickListClass} />
          </div>
        )}

        {mode === "list" && (!isStaff || selectedListClass) && (loading ? (
          <div className="grid place-items-center py-20 text-muted-foreground"><Loader2 className="size-6 animate-spin" /></div>
        ) : (
          <>
            {isStaff && (
              <button onClick={changeListClass} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3.5 py-2 text-sm font-medium transition hover:bg-accent">
                <ChevronLeft className="size-4" /> শ্রেণি বদলাও
              </button>
            )}

            {/* Quick counts — all derived straight from the lists already
                loaded below, nothing extra fetched or made up. */}
            {!isStaff && (exams.length > 0 || suggestedExams.length > 0) && (
              <div className="grid grid-cols-3 gap-3">
                <div className="rounded-2xl border border-border bg-card p-3.5 text-center shadow-sm">
                  <p className="text-xl font-bold text-foreground">{suggestedExams.length}</p>
                  <p className="text-[11px] text-muted-foreground">শিক্ষকের দেওয়া</p>
                </div>
                <div className="rounded-2xl border border-border bg-card p-3.5 text-center shadow-sm">
                  <p className="text-xl font-bold text-success">{suggestedExams.filter((e) => e.already_attempted).length}</p>
                  <p className="text-[11px] text-muted-foreground">সম্পন্ন হয়েছে</p>
                </div>
                <div className="rounded-2xl border border-border bg-card p-3.5 text-center shadow-sm">
                  <p className="text-xl font-bold text-foreground">{exams.length}</p>
                  <p className="text-[11px] text-muted-foreground">নিজের তৈরি</p>
                </div>
              </div>
            )}

            {!isStaff && suggestedExams.length > 0 && (
              <div className="space-y-3">
                <p className="flex items-center gap-1.5 text-sm font-semibold text-foreground">
                  <Sparkles className="size-4 text-primary" /> শিক্ষকের দেওয়া পরীক্ষা
                </p>
                {suggestedExams.map((e) => (
                  <button key={`sug-${e.exam_id}`}
                    onClick={() => e.already_attempted && e.attempt_id ? viewPastResult(e.attempt_id) : startTake(e.exam_id)}
                    className="group flex w-full items-center gap-3.5 rounded-2xl border border-primary/30 bg-primary/[0.03] p-4 text-left shadow-sm transition hover:border-primary/60 hover:shadow-md">
                    <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary transition group-hover:scale-105"><GraduationCap className="size-5" /></span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-semibold text-foreground">{e.title || e.chapter}</p>
                      <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
                        <span>{e.subject}</span><span className="opacity-40">·</span><span>{e.chapter}</span>
                        <span className="opacity-40">·</span><span>{e.total_marks} নম্বর</span>
                      </p>
                    </div>
                    {e.already_attempted && (
                      <span className="shrink-0 rounded-full bg-success/10 px-2.5 py-1 text-[11px] font-semibold text-success">দেওয়া হয়েছে</span>
                    )}
                    <ChevronLeft className="size-4 rotate-180 text-muted-foreground/50 transition group-hover:translate-x-0.5 group-hover:text-primary" />
                  </button>
                ))}
                <div className="border-t border-border pt-1" />
              </div>
            )}

            {visibleExams.length === 0 && (isStaff || suggestedExams.length === 0) ? (
              <div className="rounded-2xl border border-dashed border-border bg-card/50 p-12 text-center">
                <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-primary/10 text-primary"><GraduationCap className="size-7" /></span>
                <p className="mt-4 text-base font-semibold">এখনো কোনো পরীক্ষা নেই</p>
                <p className="mt-1.5 text-sm text-muted-foreground">অধ্যায় বেছে নিজের জন্য পরীক্ষা তৈরি করো — সঙ্গে সঙ্গে ফলাফল পাবে।</p>
                <button onClick={openCreate} className="mt-5 inline-flex items-center gap-1.5 rounded-full bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90">
                  <Plus className="size-4" /> প্রথম পরীক্ষা তৈরি করো
                </button>
              </div>
            ) : visibleExams.length > 0 ? (
          <div className="space-y-3">
            {!isStaff && suggestedExams.length > 0 && (
              <p className="text-sm font-semibold text-foreground">আমার তৈরি পরীক্ষা</p>
            )}
            {visibleExams.map((e) => (
              <button key={e.exam_id} onClick={() => startTake(e.exam_id)} className="group flex w-full items-center gap-3.5 rounded-2xl border border-border bg-card p-4 text-left shadow-sm transition hover:border-primary/60 hover:shadow-md">
                <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary transition group-hover:scale-105"><GraduationCap className="size-5" /></span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold text-foreground">{e.title || e.chapter}</p>
                  <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
                    <span>{e.subject}</span><span className="opacity-40">·</span><span>{e.chapter}</span>
                    <span className="opacity-40">·</span><span>{e.total_marks} নম্বর</span>
                  </p>
                </div>
                <ChevronLeft className="size-4 rotate-180 text-muted-foreground/50 transition group-hover:translate-x-0.5 group-hover:text-primary" />
              </button>
            ))}
          </div>
            ) : null}
          </>
        ))}

        {mode === "create" && isStaff && !selectedClass && (
          <div className="mx-auto w-full max-w-2xl py-6">
            <ClassSelect variant="compact" current={null} onSelect={pickCreateClass} />
          </div>
        )}

        {mode === "create" && (!isStaff || selectedClass) && (
          <div className="space-y-5">
            {isStaff && (
              <div className="flex items-center justify-between gap-3">
                <button onClick={() => { setSelectedClass(null); setBook(null); setChapter(""); setChapters([]); setQueryParam("class", null) }}
                  className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3.5 py-2 text-sm font-medium transition hover:bg-accent">
                  <ChevronLeft className="size-4" /> শ্রেণি বদলাও
                </button>
                <div className="flex gap-2 rounded-xl border border-border bg-card p-1.5 shadow-sm">
                  <button onClick={() => setCreateTab("ai")}
                    className={cn("rounded-lg px-3 py-2 text-sm font-semibold transition", createTab === "ai" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-accent")}>
                    AI দিয়ে তৈরি করো
                  </button>
                  <button onClick={() => setCreateTab("hybrid")}
                    className={cn("rounded-lg px-3 py-2 text-sm font-semibold transition", createTab === "hybrid" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-accent")}>
                    নিজে বানাও (হাইব্রিড)
                  </button>
                </div>
              </div>
            )}

            <div className="space-y-5 rounded-2xl border border-border bg-card p-5 shadow-sm sm:p-6">
              <div>
                <label className="mb-2 block text-sm font-semibold">
                  বিষয় বেছে নাও {createTab === "hybrid" && <span className="font-normal text-muted-foreground">(ঐচ্ছিক — না দিলে শুধু ম্যানুয়াল/OCR প্রশ্ন যুক্ত করা যাবে)</span>}
                </label>
                {subjects.length === 0 ? (
                  <p className="text-sm text-muted-foreground">এই শ্রেণির বই পাওয়া যায়নি।</p>
                ) : (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {subjects.map((s) => <BookPickerCard key={s.book_id} subject={s} active={book?.book_id === s.book_id} onPick={pickBook} />)}
                  </div>
                )}
              </div>

              {book && (
                <div>
                  <label className="mb-2 block text-sm font-semibold">অধ্যায়</label>
                  {loadingChapters ? (
                    <div className="flex items-center gap-2 py-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> অধ্যায় লোড হচ্ছে…</div>
                  ) : (
                    <select value={chapter} onChange={(e) => setChapter(e.target.value)} className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20">
                      <option value="">— অধ্যায় বেছে নাও —</option>
                      {chapters.map((c, i) => <option key={i} value={c}>{c}</option>)}
                    </select>
                  )}
                </div>
              )}

              {createTab === "ai" && (
                <>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-xl border border-border p-3">
                      <label className="mb-1.5 flex items-center gap-1.5 text-sm font-medium"><ListChecks className="size-4 text-primary" /> MCQ সংখ্যা</label>
                      <input type="number" min={0} max={20} value={numMcq} onChange={(e) => setNumMcq(+e.target.value)} className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20" />
                    </div>
                    <div className="rounded-xl border border-border p-3">
                      <label className="mb-1.5 flex items-center gap-1.5 text-sm font-medium"><PenLine className="size-4 text-primary" /> লিখিত সংখ্যা</label>
                      <input type="number" min={0} max={10} value={numWritten} onChange={(e) => setNumWritten(+e.target.value)} className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20" />
                    </div>
                  </div>

                  <div className="rounded-xl border border-border p-3">
                    <label className="mb-1.5 block text-sm font-medium">
                      সময়সীমা (মিনিট) <span className="font-normal text-muted-foreground">(ঐচ্ছিক — ফাঁকা রাখলে সময়সীমা থাকবে না)</span>
                    </label>
                    <input type="number" min={1} max={600} value={timeLimit} onChange={(e) => setTimeLimit(e.target.value)} placeholder="যেমন: ৩০"
                      className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20" />
                  </div>

                  <button onClick={generate} disabled={!book || !chapter || generating || (!numMcq && !numWritten)}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-3 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90 disabled:opacity-50">
                    {generating ? <><Loader2 className="size-4 animate-spin" /> প্রশ্ন তৈরি হচ্ছে…</> : "পরীক্ষা তৈরি করো"}
                  </button>
                </>
              )}
            </div>

            {createTab === "hybrid" && isStaff && (
              <ExamBuilder book={book} chapter={chapter} onDone={startTake} />
            )}
          </div>
        )}

        {mode === "take" && exam && (
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-2.5 shadow-sm">
              <p className="text-sm text-muted-foreground">উত্তর দেওয়া হয়েছে <span className="font-semibold text-foreground">{answeredCount}/{exam.questions.length}</span></p>
              {remainingSec != null && (
                <p className={cn("flex items-center gap-1 text-sm font-semibold tabular-nums",
                  remainingSec <= 60 ? "text-destructive" : "text-foreground")}>
                  ⏱ {String(Math.floor(remainingSec / 60)).padStart(2, "0")}:{String(remainingSec % 60).padStart(2, "0")}
                </p>
              )}
              <div className="h-1.5 w-28 overflow-hidden rounded-full bg-muted">
                <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${(answeredCount / Math.max(1, exam.questions.length)) * 100}%` }} />
              </div>
            </div>
            {exam.questions.map((q, idx) => (
              <div key={q.id} className="rounded-2xl border border-border bg-card p-4 shadow-sm sm:p-5">
                <div className="mb-3 flex items-start gap-2.5">
                  <span className="grid size-7 shrink-0 place-items-center rounded-full bg-primary/10 text-xs font-bold text-primary">{idx + 1}</span>
                  <div className="answer-prose min-w-0 flex-1 text-sm font-medium">{<FormattedContent text={q.prompt} />}</div>
                  <span className="shrink-0 rounded-full bg-muted px-2.5 py-0.5 text-[11px] font-medium text-muted-foreground">{q.marks} নম্বর</span>
                </div>
                {q.type === "mcq" ? (
                  <div className="ml-9 space-y-2">
                    {q.options.map((o, oi) => {
                      const sel = mcqChoices[q.id] === oi
                      return (
                        <label key={oi} className={cn("flex cursor-pointer items-center gap-2.5 rounded-xl border px-3 py-2.5 text-sm transition", sel ? "border-primary bg-primary/5 ring-1 ring-primary/20" : "border-border hover:border-primary/40 hover:bg-accent/30")}>
                          <input type="radio" name={`q${q.id}`} checked={sel} onChange={() => setMcqChoices({ ...mcqChoices, [q.id]: oi })} className="sr-only" />
                          <span className={cn("grid size-6 shrink-0 place-items-center rounded-full border text-xs font-bold", sel ? "border-primary bg-primary text-primary-foreground" : "border-border text-muted-foreground")}>{MCQ_LETTERS[oi] || oi + 1}</span>
                          <span className="answer-prose">{<FormattedContent text={o} />}</span>
                        </label>
                      )
                    })}
                  </div>
                ) : (
                  <div className="ml-9">
                    <label className={cn("flex cursor-pointer items-center gap-2 rounded-xl border border-dashed px-3 py-3 text-sm transition", files[q.id] ? "border-success/50 bg-success/5 text-success" : "border-border text-muted-foreground hover:border-primary hover:bg-accent/30")}>
                      {files[q.id] ? <CheckCircle2 className="size-4" /> : <Upload className="size-4" />}
                      <span className="truncate">{files[q.id] ? files[q.id].name : "খাতায় লিখে ছবি তোলো / আপলোড করো"}</span>
                      <input type="file" accept="image/*" capture="environment" className="hidden"
                        onChange={(e) => { const f = e.target.files?.[0]; if (f) setFiles({ ...files, [q.id]: f }) }} />
                    </label>
                  </div>
                )}
              </div>
            ))}
            <button onClick={submit} disabled={submitting}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-3 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90 disabled:opacity-50">
              {submitting ? <><Loader2 className="size-4 animate-spin" /> জমা ও মূল্যায়ন হচ্ছে…</> : "জমা দাও"}
            </button>
          </div>
        )}

        {mode === "result" && result && (
          <div className="space-y-4">
            {viewingPastResult && (
              <p className="rounded-xl border border-border bg-muted/40 px-4 py-2.5 text-center text-sm text-muted-foreground">
                এটি তোমার আগে জমা দেওয়া ফলাফল — এই পরীক্ষা একবারই দেওয়া যায়, তাই পুনরায় দেওয়া যাবে না।
              </p>
            )}
            <div className="overflow-hidden rounded-2xl border border-primary/30 bg-gradient-to-br from-primary/10 to-primary/5 p-6 text-center">
              <p className="text-sm text-muted-foreground">তোমার স্কোর</p>
              <p className="mt-1 text-4xl font-extrabold text-primary">{result.score}<span className="text-2xl text-muted-foreground"> / {result.total_marks}</span></p>
              {result.items.some((it) => it.is_correct === false) && (
                <button
                  onClick={() => onLearnFromMistakes(buildMistakesPrompt(result))}
                  className="mt-4 inline-flex items-center gap-1.5 rounded-full bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90"
                >
                  <Sparkles className="size-4" /> ভুল প্রশ্নগুলো চ্যাটবটে শিখতে যাও
                </button>
              )}
            </div>
            {result.items.map((it, idx) => (
              <div key={it.question_id} className="rounded-2xl border border-border bg-card p-4 shadow-sm sm:p-5">
                <div className="mb-3 flex items-start gap-2.5">
                  <span className="grid size-7 shrink-0 place-items-center rounded-full bg-muted text-xs font-bold">{idx + 1}</span>
                  <div className="answer-prose min-w-0 flex-1 text-sm font-medium">{<FormattedContent text={it.prompt} />}</div>
                  <span className={cn("shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-semibold",
                    it.is_correct === true ? "bg-success/10 text-success"
                      : it.is_correct === false ? "bg-destructive/10 text-destructive"
                      : "bg-muted text-muted-foreground")}>
                    {it.is_correct == null ? "মূল্যায়ন বাকি" : `${it.awarded_marks ?? 0}/${it.marks}`}
                  </span>
                </div>
                {it.type === "mcq" && (
                  <div className="ml-9 space-y-1.5">
                    {it.options.map((o, oi) => (
                      <div key={oi} className={cn("flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm",
                        oi === it.correct_option ? "bg-success/10" : oi === it.your_choice ? "bg-destructive/10" : "")}>
                        {oi === it.correct_option ? <CheckCircle2 className="size-4 shrink-0 text-success" /> : oi === it.your_choice ? <XCircle className="size-4 shrink-0 text-destructive" /> : <span className="grid size-4 shrink-0 place-items-center text-[10px] font-bold text-muted-foreground">{MCQ_LETTERS[oi] || oi + 1}</span>}
                        <span className="answer-prose">{<FormattedContent text={o} />}</span>
                      </div>
                    ))}
                  </div>
                )}
                {it.your_answer_text && <p className="ml-9 mt-2 rounded-xl bg-muted/50 p-2.5 text-xs text-muted-foreground"><b className="text-foreground">তোমার উত্তর:</b> {it.your_answer_text}</p>}
                {it.feedback && <div className="answer-prose ml-9 mt-2 rounded-xl border border-border bg-background p-3 text-sm">{<FormattedContent text={it.feedback} />}</div>}
              </div>
            ))}
          </div>
        )}
      </div>
    </SectionShell>
  )
}

function BookPickerCard({ subject, active, onPick }: { subject: SubjectInfo; active: boolean; onPick: (s: SubjectInfo) => void }) {
  return (
    <button onClick={() => onPick(subject)}
      className={cn("flex items-center gap-2.5 rounded-xl border p-3 text-left text-sm transition",
        active ? "border-primary bg-primary/5 ring-1 ring-primary/30" : "border-border hover:border-primary/50 hover:bg-accent/40")}>
      <span className={cn("grid size-9 shrink-0 place-items-center rounded-lg", active ? "bg-primary text-primary-foreground" : "bg-primary/10 text-primary")}>
        <FileText className="size-4" />
      </span>
      <span className="min-w-0">
        <span className="block truncate font-medium text-foreground">{subject.subject}</span>
      </span>
    </button>
  )
}
