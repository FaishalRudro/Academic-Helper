/**
 * Tiny helpers for persisting a view's navigation state (which book/class/exam
 * is open) in the URL query string, so a page reload restores exactly where
 * the user was instead of resetting to that view's default screen.
 *
 * Uses history.replaceState (not push) — these are sub-navigation details
 * within a single "view", not new history entries the back button should
 * step through one at a time.
 */

export function getQueryParam(name: string): string | null {
  if (typeof window === "undefined") return null
  return new URLSearchParams(window.location.search).get(name)
}

export function setQueryParam(name: string, value: string | null) {
  if (typeof window === "undefined") return
  const url = new URL(window.location.href)
  if (value === null || value === "") url.searchParams.delete(name)
  else url.searchParams.set(name, value)
  window.history.replaceState({}, "", url)
}
