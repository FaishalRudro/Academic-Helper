import { apiRequest } from "@/lib/http"
import type { SubjectInfo, ChaptersResponse, ReadingResponse } from "@/lib/types"

export const readingApi = {
  subjects(className?: string | null) {
    return apiRequest<{ subjects: SubjectInfo[] }>({
      method: "GET",
      url: "/subjects",
      params: className ? { class_name: className } : {},
    })
  },
  chapters(bookId: string) {
    return apiRequest<ChaptersResponse>({ method: "GET", url: `/books/${encodeURIComponent(bookId)}/chapters` })
  },
  read(bookId: string) {
    return apiRequest<ReadingResponse>({ method: "GET", url: `/reading/${encodeURIComponent(bookId)}` })
  },
}
