import { useState, useCallback, useEffect, useRef } from "react"
import { sessionsApi } from "@/lib/api/sessions"
import { getApiErrorMessage } from "@/lib/http"
import type { SessionSummary, SessionDetailResponse } from "@/lib/types"

export function useSessions(enabled: boolean) {
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState("")

  const [hasMore, setHasMore] = useState(false)
  const [page, setPage] = useState(1) // display only
  const [isLoadingMore, setIsLoadingMore] = useState(false)
  // Track the current page in a ref so `loadSessions` stays stable (deps: [enabled])
  // and the mount effect never re-fires to clobber an appended list back to page 1.
  const pageRef = useRef(1)

  const loadSessions = useCallback(async (reset = true) => {
    if (!enabled) return
    if (reset) {
      setIsLoading(true)
    } else {
      setIsLoadingMore(true)
    }
    setError("")

    try {
      const currentPage = reset ? 1 : pageRef.current + 1
      const response = await sessionsApi.getSessions(currentPage, 30) // Use size 30

      setSessions((prev) => reset ? response.sessions : [...prev, ...response.sessions])
      setHasMore(response.page * response.size < response.total)
      pageRef.current = currentPage
      setPage(currentPage)
    } catch (err) {
      setError(getApiErrorMessage(err))
    } finally {
      if (reset) setIsLoading(false)
      else setIsLoadingMore(false)
    }
  }, [enabled])

  useEffect(() => {
    loadSessions()
    // Stable dep: only (re)load on mount / when `enabled` flips — not on page changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled])

  const deleteSession = useCallback(async (id: number) => {
    try {
      await sessionsApi.deleteSession(id)
      setSessions((prev) => prev.filter((s) => s.id !== id))
    } catch (err) {
      setError(getApiErrorMessage(err))
      throw err
    }
  }, [])

  const pinSession = useCallback(async (id: number, isPinned: boolean) => {
    try {
      await sessionsApi.pinSession(id, isPinned)
      setSessions((prev) =>
        prev.map((s) => (s.id === id ? { ...s, is_pinned: isPinned } : s))
      )
      loadSessions() // To keep the list sorted by pinned
    } catch (err) {
      setError(getApiErrorMessage(err))
      throw err
    }
  }, [loadSessions])

  return {
    sessions,
    isLoading,
    isLoadingMore,
    hasMore,
    error,
    loadSessions,
    loadMoreSessions: () => loadSessions(false),
    deleteSession,
    pinSession,
  }
}
