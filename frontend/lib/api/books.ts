import { apiRequest } from "@/lib/http"
import type { BookListResponse, BookIngestResponse } from "@/lib/types"

export const booksApi = {
  list(page: number = 1, size: number = 10, className?: string | null) {
    return apiRequest<BookListResponse>({
      method: "GET",
      url: "/books",
      params: className ? { page, size, class_name: className } : { page, size },
    })
  },

  upload(file: File, bookName: string, className: string, year: string = "") {
    const formData = new FormData()
    formData.append("file", file)
    formData.append("book_name", bookName)
    formData.append("class_name", className)
    formData.append("year", year)

    return apiRequest<BookIngestResponse>({
      method: "POST",
      url: `/books/upload`,
      data: formData,
    })
  },

  delete(lawId: string) {
    return apiRequest<void>({
      method: "DELETE",
      url: `/books/${encodeURIComponent(lawId)}`,
    })
  },
}
