import { useCallback, useEffect, useState } from "react"
import { booksApi } from "@/lib/api/books"
import { getApiErrorMessage } from "@/lib/http"
import type { BookInfo } from "@/lib/types"

export function useBooks(enabled: boolean) {
  const [books, setBooks] = useState<BookInfo[]>([])
  const [isLoadingBooks, setIsLoadingLaws] = useState(false)
  const [uploadMessage, setUploadMessage] = useState("")
  const [isUploading, setIsUploading] = useState(false)
  const [deletingBookId, setDeletingLawId] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(10)
  const [total, setTotal] = useState(0)

  const loadBooks = useCallback(async () => {
    if (!enabled) return

    setIsLoadingLaws(true)

    try {
      const response = await booksApi.list(page, size)
      
      if (response.books.length === 0 && response.total > 0 && page > 1) {
        setPage(Math.max(1, Math.ceil(response.total / size)))
        return
      }
      
      setBooks(response.books)
      setTotal(response.total)
    } catch (error) {
      setUploadMessage(getApiErrorMessage(error))
    } finally {
      setIsLoadingLaws(false)
    }
  }, [enabled, page, size])

  useEffect(() => {
    if (!enabled) {
      setBooks([])
      setUploadMessage("")
      return
    }

    loadBooks()
  }, [enabled, loadBooks])

  const uploadBook = useCallback(
    async (file: File, bookName: string, className: string, year: string) => {
      setIsUploading(true)
      setUploadMessage("")

      try {
        const response = await booksApi.upload(file, bookName, className, year)
        setUploadMessage(response.message || "Upload started in background.")
        await loadBooks()
      } catch (error) {
        setUploadMessage(getApiErrorMessage(error))
      } finally {
        setIsUploading(false)
      }
    },
    [loadBooks],
  )

  const deleteBook = useCallback(
    async (book: BookInfo) => {
      setDeletingLawId(book.book_id)
      setUploadMessage("")

      try {
        await booksApi.delete(book.book_id)
        await loadBooks()
      } catch (error) {
        setUploadMessage(getApiErrorMessage(error))
      } finally {
        setDeletingLawId(null)
      }
    },
    [loadBooks],
  )

  return {
    books,
    isLoadingBooks,
    uploadMessage,
    isUploading,
    deletingBookId,
    page,
    size,
    total,
    setPage,
    setSize,
    setUploadMessage,
    loadBooks,
    uploadBook,
    deleteBook,
  }
}
