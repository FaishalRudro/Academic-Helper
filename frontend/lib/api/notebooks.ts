import { apiRequest } from "@/lib/http"
import type { Note, NoteSubject } from "@/lib/types"

export type NoteCreatePayload = {
  subject: string
  content: string
  chapter?: string | null
  source_type?: "chat" | "reading" | "manual"
  book_id?: string | null
}

export const notebooksApi = {
  list(subject?: string | null) {
    return apiRequest<Note[]>({ method: "GET", url: "/notes", params: subject ? { subject } : {} })
  },
  subjects() {
    return apiRequest<{ subjects: NoteSubject[] }>({ method: "GET", url: "/notes/subjects" })
  },
  create(payload: NoteCreatePayload) {
    return apiRequest<Note>({ method: "POST", url: "/notes", data: payload })
  },
  update(id: number, payload: { content?: string; subject?: string; chapter?: string | null }) {
    return apiRequest<Note>({ method: "PATCH", url: `/notes/${id}`, data: payload })
  },
  remove(id: number) {
    return apiRequest<{ detail: string }>({ method: "DELETE", url: `/notes/${id}` })
  },
}
