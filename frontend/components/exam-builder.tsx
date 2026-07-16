import { useEffect, useState } from "react"
import { Loader2, Plus, Sparkles, PenLine, Camera, Trash2, Pencil, Check, X } from "lucide-react"
import { examsApi } from "@/lib/api/exams"
import { getApiErrorMessage } from "@/lib/http"
import { FormattedContent } from "@/lib/format"
import type { SubjectInfo, ExamQuestion, OcrQuestionDraft } from "@/lib/types"
import { cn } from "@/lib/utils"

const MCQ_LETTERS = ["ক", "খ", "গ", "ঘ"]

type QuestionFormState = {
  q_type: "mcq" | "written"
  prompt: string
  options: string[]
  correct_index: number
  marks: number
  solution: string
}

const EMPTY_FORM: QuestionFormState = {
  q_type: "mcq", prompt: "", options: ["", "", "", ""], correct_index: 0, marks: 1, solution: "",
}

/**
 * Hybrid exam builder (teacher/super-admin only): start an empty exam shell,
 * then mix any combination of AI-generated, hand-typed, and OCR'd questions
 * into it. Every add/edit/delete hits the backend immediately — there's no
 * separate "save" step, the exam is live from the moment it's created.
 */
export function ExamBuilder({
  book, chapter,
  onDone,
}: {
  book: SubjectInfo | null
  chapter: string
  onDone: (examId: number) => void
}) {
  const [examId, setExamId] = useState<number | null>(null)
  const [title, setTitle] = useState("")
  const [timeLimit, setTimeLimit] = useState("")
  const [questions, setQuestions] = useState<ExamQuestion[]>([])
  const [totalMarks, setTotalMarks] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")

  // AI-append panel
  const [aiInstruction, setAiInstruction] = useState("")
  const [aiNumMcq, setAiNumMcq] = useState(3)
  const [aiNumWritten, setAiNumWritten] = useState(0)
  const [generating, setGenerating] = useState(false)

  // manual-add panel
  const [manualForm, setManualForm] = useState<QuestionFormState>(EMPTY_FORM)
  const [savingManual, setSavingManual] = useState(false)

  // OCR panel
  const [ocrDraft, setOcrDraft] = useState<QuestionFormState | null>(null)
  const [ocrLoading, setOcrLoading] = useState(false)
  const [savingOcr, setSavingOcr] = useState(false)

  // edit-in-place
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editForm, setEditForm] = useState<QuestionFormState>(EMPTY_FORM)
  const [savingEdit, setSavingEdit] = useState(false)

  async function refreshQuestions(id: number) {
    const detail = await examsApi.get(id)
    setQuestions(detail.questions)
    setTotalMarks(detail.total_marks)
  }

  async function start() {
    setError("")
    if (!title.trim()) { setError("পরীক্ষার একটা নাম দাও।"); return }
    setLoading(true)
    try {
      const r = await examsApi.createManual({
        title: title.trim(),
        class_name: book?.class_name ?? null,
        subject: book?.subject ?? null,
        book_id: book?.book_id ?? null,
        chapter: chapter || null,
        time_limit_minutes: timeLimit.trim() ? Number(timeLimit) : null,
      })
      setExamId(r.exam_id)
      setTotalMarks(r.total_marks)
    } catch (e) { setError(getApiErrorMessage(e) || "শুরু করা যায়নি।") }
    finally { setLoading(false) }
  }

  async function generateMore() {
    if (!examId) return
    if (!aiNumMcq && !aiNumWritten) { setError("অন্তত ১টি প্রশ্ন সংখ্যা দাও।"); return }
    setGenerating(true); setError("")
    try {
      await examsApi.generateMore(examId, { num_mcq: aiNumMcq, num_written: aiNumWritten, instruction: aiInstruction || null })
      await refreshQuestions(examId)
      setAiInstruction("")
    } catch (e) { setError(getApiErrorMessage(e) || "AI দিয়ে প্রশ্ন তৈরি করা যায়নি — এই exam-টা কোনো বই/অধ্যায়ের সাথে যুক্ত থাকলেই এটা কাজ করে।") }
    finally { setGenerating(false) }
  }

  async function addManual() {
    if (!examId) return
    if (!manualForm.prompt.trim()) { setError("প্রশ্নটা লেখো।"); return }
    if (manualForm.q_type === "mcq" && manualForm.options.some((o) => !o.trim())) {
      setError("সবগুলো অপশন পূরণ করো।"); return
    }
    setSavingManual(true); setError("")
    try {
      await examsApi.addQuestion(examId, manualForm)
      await refreshQuestions(examId)
      setManualForm(EMPTY_FORM)
    } catch (e) { setError(getApiErrorMessage(e) || "প্রশ্ন যুক্ত করা যায়নি।") }
    finally { setSavingManual(false) }
  }

  async function onPickOcrFile(file: File) {
    setOcrLoading(true); setError(""); setOcrDraft(null)
    try {
      const d: OcrQuestionDraft = await examsApi.ocrExtract(file)
      setOcrDraft({
        q_type: d.q_type, prompt: d.prompt,
        options: d.q_type === "mcq" ? [...d.options, "", "", "", ""].slice(0, 4) : ["", "", "", ""],
        correct_index: d.correct_index, marks: d.marks, solution: d.solution,
      })
    } catch (e) { setError(getApiErrorMessage(e) || "ছবি থেকে প্রশ্ন বোঝা যায়নি।") }
    finally { setOcrLoading(false) }
  }

  async function confirmOcr() {
    if (!examId || !ocrDraft) return
    if (ocrDraft.q_type === "mcq" && ocrDraft.options.some((o) => !o.trim())) {
      setError("সবগুলো অপশন পূরণ করো।"); return
    }
    setSavingOcr(true); setError("")
    try {
      await examsApi.addQuestion(examId, ocrDraft)
      await refreshQuestions(examId)
      setOcrDraft(null)
    } catch (e) { setError(getApiErrorMessage(e) || "প্রশ্ন যুক্ত করা যায়নি।") }
    finally { setSavingOcr(false) }
  }

  function startEdit(q: ExamQuestion) {
    setEditingId(q.id)
    setEditForm({
      q_type: q.type, prompt: q.prompt,
      options: q.type === "mcq" ? [...q.options, "", "", "", ""].slice(0, 4) : ["", "", "", ""],
      correct_index: 0, marks: q.marks, solution: "",
    })
  }

  async function saveEdit() {
    if (!examId || editingId == null) return
    setSavingEdit(true); setError("")
    try {
      await examsApi.editQuestion(examId, editingId, editForm)
      await refreshQuestions(examId)
      setEditingId(null)
    } catch (e) { setError(getApiErrorMessage(e) || "প্রশ্ন এডিট করা যায়নি।") }
    finally { setSavingEdit(false) }
  }

  async function removeQuestion(id: number) {
    if (!examId) return
    setError("")
    try {
      await examsApi.deleteQuestion(examId, id)
      await refreshQuestions(examId)
    } catch (e) { setError(getApiErrorMessage(e) || "প্রশ্ন মুছা যায়নি।") }
  }

  if (!examId) {
    return (
      <div className="space-y-4 rounded-2xl border border-border bg-card p-5 shadow-sm sm:p-6">
        {error && <p className="rounded-xl border border-destructive/40 bg-destructive/5 px-4 py-2.5 text-sm text-destructive">{error}</p>}
        <div>
          <label className="mb-2 block text-sm font-semibold">পরীক্ষার নাম</label>
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="যেমন: প্রথম অধ্যায় — মূল্যায়ন"
            className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20" />
        </div>
        <div>
          <label className="mb-2 block text-sm font-semibold">সময়সীমা (মিনিট) <span className="font-normal text-muted-foreground">(ঐচ্ছিক — ফাঁকা রাখলে সময়সীমা থাকবে না)</span></label>
          <input type="number" min={1} max={600} value={timeLimit} onChange={(e) => setTimeLimit(e.target.value)} placeholder="যেমন: ৩০"
            className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20" />
        </div>
        <button onClick={start} disabled={loading}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-3 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90 disabled:opacity-50">
          {loading ? <><Loader2 className="size-4 animate-spin" /> শুরু হচ্ছে…</> : "পরীক্ষা শুরু করো"}
        </button>
      </div>
    )
  }

  return (
    <div className="space-y-5">
      {error && <p className="rounded-xl border border-destructive/40 bg-destructive/5 px-4 py-2.5 text-sm text-destructive">{error}</p>}

      <div className="flex items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-2.5 shadow-sm">
        <p className="text-sm">
          <span className="font-semibold">{questions.length}</span> টা প্রশ্ন যুক্ত হয়েছে ·{" "}
          <span className="font-semibold">{totalMarks}</span> নম্বর
        </p>
        <button onClick={() => onDone(examId)} className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground shadow-sm transition hover:opacity-90">
          পরীক্ষা দেখো/দাও →
        </button>
      </div>

      {/* Current question list */}
      {questions.length > 0 && (
        <div className="space-y-2.5">
          {questions.map((q, idx) => (
            <div key={q.id} className="rounded-xl border border-border bg-card p-3.5 shadow-sm">
              {editingId === q.id ? (
                <QuestionForm form={editForm} onChange={setEditForm} />
              ) : (
                <div className="flex items-start gap-2.5">
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-primary/10 text-[11px] font-bold text-primary">{idx + 1}</span>
                  <div className="answer-prose min-w-0 flex-1 text-sm">{<FormattedContent text={q.prompt} />}</div>
                  <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">{q.marks} নম্বর</span>
                </div>
              )}
              <div className="mt-2 flex items-center justify-end gap-2">
                {editingId === q.id ? (
                  <>
                    <button onClick={saveEdit} disabled={savingEdit} className="inline-flex items-center gap-1 rounded-full bg-primary px-3 py-1 text-xs font-semibold text-primary-foreground disabled:opacity-50">
                      {savingEdit ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />} সেভ
                    </button>
                    <button onClick={() => setEditingId(null)} className="inline-flex items-center gap-1 rounded-full border border-border px-3 py-1 text-xs font-medium hover:bg-accent">
                      <X className="size-3.5" /> বাতিল
                    </button>
                  </>
                ) : (
                  <>
                    <button onClick={() => startEdit(q)} className="inline-flex items-center gap-1 rounded-full border border-border px-3 py-1 text-xs font-medium hover:bg-accent">
                      <Pencil className="size-3.5" /> এডিট
                    </button>
                    <button onClick={() => removeQuestion(q.id)} className="inline-flex items-center gap-1 rounded-full border border-destructive/30 px-3 py-1 text-xs font-medium text-destructive hover:bg-destructive/5">
                      <Trash2 className="size-3.5" /> মুছো
                    </button>
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* AI-append panel */}
      <div className="space-y-3 rounded-2xl border border-border bg-card p-4 shadow-sm">
        <p className="flex items-center gap-1.5 text-sm font-semibold"><Sparkles className="size-4 text-primary" /> AI দিয়ে যুক্ত করো</p>
        <textarea value={aiInstruction} onChange={(e) => setAiInstruction(e.target.value)} rows={2}
          placeholder="নির্দেশনা (ঐচ্ছিক) — যেমন: 'শুধু কঠিন প্রশ্ন বানাও' বা 'ব্যবহারিক সমস্যা নিয়ে প্রশ্ন দাও'"
          className="w-full resize-none rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20" />
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-muted-foreground">MCQ সংখ্যা</label>
            <input type="number" min={0} max={20} value={aiNumMcq} onChange={(e) => setAiNumMcq(+e.target.value)}
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20" />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-muted-foreground">লিখিত সংখ্যা</label>
            <input type="number" min={0} max={10} value={aiNumWritten} onChange={(e) => setAiNumWritten(+e.target.value)}
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20" />
          </div>
        </div>
        <button onClick={generateMore} disabled={generating}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-primary/40 bg-primary/5 px-4 py-2.5 text-sm font-semibold text-primary transition hover:bg-primary/10 disabled:opacity-50">
          {generating ? <><Loader2 className="size-4 animate-spin" /> তৈরি হচ্ছে…</> : "AI দিয়ে যুক্ত করো"}
        </button>
      </div>

      {/* OCR panel */}
      <div className="space-y-3 rounded-2xl border border-border bg-card p-4 shadow-sm">
        <p className="flex items-center gap-1.5 text-sm font-semibold"><Camera className="size-4 text-primary" /> ছবি থেকে প্রশ্ন যুক্ত করো</p>
        <label className={cn("flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-dashed px-3 py-3 text-sm transition",
          ocrLoading ? "border-primary/50 text-primary" : "border-border text-muted-foreground hover:border-primary hover:bg-accent/30")}>
          {ocrLoading ? <Loader2 className="size-4 animate-spin" /> : <Camera className="size-4" />}
          <span>{ocrLoading ? "প্রশ্ন বোঝা হচ্ছে…" : "প্রশ্নের ছবি তোলো / আপলোড করো"}</span>
          <input type="file" accept="image/*" capture="environment" className="hidden" disabled={ocrLoading}
            onChange={(e) => { const f = e.target.files?.[0]; if (f) onPickOcrFile(f) }} />
        </label>
        {ocrDraft && (
          <div className="space-y-3 rounded-xl border border-primary/30 bg-primary/5 p-3.5">
            <p className="text-xs font-medium text-muted-foreground">রিভিউ করে ঠিক করে নাও, তারপর যুক্ত করো —</p>
            <QuestionForm form={ocrDraft} onChange={setOcrDraft} />
            <div className="flex items-center justify-end gap-2">
              <button onClick={confirmOcr} disabled={savingOcr} className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground disabled:opacity-50">
                {savingOcr ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />} প্রশ্নে যুক্ত করো
              </button>
              <button onClick={() => setOcrDraft(null)} className="inline-flex items-center gap-1.5 rounded-full border border-border px-3.5 py-1.5 text-xs font-medium hover:bg-accent">
                <X className="size-3.5" /> বাতিল
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Manual-add panel */}
      <div className="space-y-3 rounded-2xl border border-border bg-card p-4 shadow-sm">
        <p className="flex items-center gap-1.5 text-sm font-semibold"><PenLine className="size-4 text-primary" /> নিজে লিখে প্রশ্ন যুক্ত করো</p>
        <QuestionForm form={manualForm} onChange={setManualForm} />
        <button onClick={addManual} disabled={savingManual}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90 disabled:opacity-50">
          {savingManual ? <><Loader2 className="size-4 animate-spin" /> যুক্ত হচ্ছে…</> : <><Plus className="size-4" /> প্রশ্নে যুক্ত করো</>}
        </button>
      </div>
    </div>
  )
}

/** Shared editable form for a single question — used by manual-add, OCR review, and edit-in-place. */
function QuestionForm({ form, onChange }: { form: QuestionFormState; onChange: (f: QuestionFormState) => void }) {
  return (
    <div className="space-y-3">
      <div className="flex gap-2">
        {(["mcq", "written"] as const).map((t) => (
          <button key={t} type="button" onClick={() => onChange({ ...form, q_type: t })}
            className={cn("rounded-full px-3 py-1 text-xs font-semibold transition",
              form.q_type === t ? "bg-primary text-primary-foreground" : "border border-border text-muted-foreground hover:bg-accent")}>
            {t === "mcq" ? "MCQ" : "লিখিত"}
          </button>
        ))}
      </div>

      <textarea value={form.prompt} onChange={(e) => onChange({ ...form, prompt: e.target.value })} rows={2} placeholder="প্রশ্ন লেখো (গণিত হলে $..$ দিয়ে মুড়ো)"
        className="w-full resize-none rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20" />

      {form.q_type === "mcq" && (
        <div className="space-y-2">
          {[0, 1, 2, 3].map((i) => (
            <label key={i} className="flex items-center gap-2">
              <input type="radio" name="correct" checked={form.correct_index === i} onChange={() => onChange({ ...form, correct_index: i })} className="size-4 accent-current" />
              <span className="grid size-6 shrink-0 place-items-center rounded-full border border-border text-[11px] font-bold text-muted-foreground">{MCQ_LETTERS[i]}</span>
              <input value={form.options[i] || ""} onChange={(e) => {
                const opts = [...form.options]; opts[i] = e.target.value; onChange({ ...form, options: opts })
              }} placeholder={`অপশন ${MCQ_LETTERS[i]}`}
                className="min-w-0 flex-1 rounded-lg border border-border bg-background px-3 py-1.5 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20" />
            </label>
          ))}
          <p className="pl-8 text-[11px] text-muted-foreground">রেডিও বাটনে ক্লিক করে সঠিক উত্তর বেছে দাও।</p>
        </div>
      )}

      <div className="grid grid-cols-[100px_1fr] gap-3">
        <div>
          <label className="mb-1 block text-xs font-medium text-muted-foreground">মার্কস</label>
          <input type="number" min={1} max={100} value={form.marks} onChange={(e) => onChange({ ...form, marks: +e.target.value })}
            className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20" />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-muted-foreground">সমাধান / রুব্রিক (ঐচ্ছিক)</label>
          <input value={form.solution} onChange={(e) => onChange({ ...form, solution: e.target.value })}
            className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20" />
        </div>
      </div>
    </div>
  )
}
