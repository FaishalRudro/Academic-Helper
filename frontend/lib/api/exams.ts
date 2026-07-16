import { apiRequest } from "@/lib/http"
import type { ExamSummary, ExamDetail, ExamResult, OcrQuestionDraft, SuggestedExam } from "@/lib/types"

export type GenerateExamPayload = {
  book_id: string
  chapter: string
  subject?: string | null
  num_mcq?: number
  num_written?: number
  instruction?: string | null
  time_limit_minutes?: number | null
}

export type ManualExamPayload = {
  title: string
  class_name?: string | null
  subject?: string | null
  book_id?: string | null
  chapter?: string | null
  time_limit_minutes?: number | null
}

export type ManualQuestionPayload = {
  q_type: "mcq" | "written"
  prompt: string
  options?: string[]
  correct_index?: number
  marks?: number
  solution?: string | null
}

export type GenerateMorePayload = {
  num_mcq?: number
  num_written?: number
  instruction?: string | null
}

export const examsApi = {
  generate(payload: GenerateExamPayload) {
    return apiRequest<{ exam_id: number; title: string; total_marks: number; num_questions: number }>({
      method: "POST", url: "/exams/generate", data: payload,
    })
  },
  list() {
    return apiRequest<{ exams: ExamSummary[] }>({ method: "GET", url: "/exams" })
  },
  // Teacher/admin-authored tests targeting the student's own class.
  suggested() {
    return apiRequest<{ exams: SuggestedExam[] }>({ method: "GET", url: "/exams/suggested" })
  },
  get(examId: number) {
    return apiRequest<ExamDetail>({ method: "GET", url: `/exams/${examId}` })
  },
  start(examId: number) {
    return apiRequest<{ attempt_id: number; started_at: string | null; time_limit_minutes: number | null }>({
      method: "POST", url: `/exams/${examId}/start`,
    })
  },
  answerMcq(attemptId: number, questionId: number, choice: number) {
    return apiRequest<{ detail: string }>({
      method: "POST", url: `/attempts/${attemptId}/answer-mcq`,
      data: { question_id: questionId, choice },
    })
  },
  answerWritten(attemptId: number, questionId: number, file: File) {
    const form = new FormData()
    form.append("question_id", String(questionId))
    form.append("file", file)
    return apiRequest<{ detail: string }>({
      method: "POST", url: `/attempts/${attemptId}/answer-written`, data: form,
      headers: { "Content-Type": "multipart/form-data" },
    })
  },
  submit(attemptId: number) {
    return apiRequest<{ attempt_id: number; score: number; total_marks: number }>({
      method: "POST", url: `/attempts/${attemptId}/submit`,
    })
  },
  result(attemptId: number) {
    return apiRequest<ExamResult>({ method: "GET", url: `/attempts/${attemptId}/result` })
  },

  // ── manual / hybrid exam building (teacher, super admin only) ──
  createManual(payload: ManualExamPayload) {
    return apiRequest<{ exam_id: number; title: string; total_marks: number; num_questions: number }>({
      method: "POST", url: "/exams/manual", data: payload,
    })
  },
  addQuestion(examId: number, payload: ManualQuestionPayload) {
    return apiRequest<{ question_id: number; total_marks: number }>({
      method: "POST", url: `/exams/${examId}/questions`, data: payload,
    })
  },
  editQuestion(examId: number, questionId: number, payload: ManualQuestionPayload) {
    return apiRequest<{ detail: string; total_marks: number }>({
      method: "PATCH", url: `/exams/${examId}/questions/${questionId}`, data: payload,
    })
  },
  deleteQuestion(examId: number, questionId: number) {
    return apiRequest<{ detail: string; total_marks: number }>({
      method: "DELETE", url: `/exams/${examId}/questions/${questionId}`,
    })
  },
  generateMore(examId: number, payload: GenerateMorePayload) {
    return apiRequest<{ added: number; total_marks: number }>({
      method: "POST", url: `/exams/${examId}/questions/generate`, data: payload,
    })
  },
  ocrExtract(file: File) {
    const form = new FormData()
    form.append("file", file)
    return apiRequest<OcrQuestionDraft>({
      method: "POST", url: "/exams/questions/ocr-extract", data: form,
      headers: { "Content-Type": "multipart/form-data" },
    })
  },
}
