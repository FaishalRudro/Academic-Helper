import { useCallback, useEffect, useState } from "react"
import { classesApi } from "@/lib/api/classes"
import type { ClassInfo } from "@/lib/types"

/**
 * Fetches the distinct classes that currently have ingested books.
 * Drives the student class picker/switcher and the teacher/admin class filter.
 */
export function useClasses(enabled: boolean = true) {
  const [classes, setClasses] = useState<ClassInfo[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState("")

  const refresh = useCallback(async () => {
    setIsLoading(true)
    setError("")
    try {
      const res = await classesApi.list()
      setClasses(res.classes ?? [])
    } catch (err) {
      setError("শ্রেণির তালিকা আনা যায়নি।")
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    if (enabled) refresh()
  }, [enabled, refresh])

  return { classes, isLoading, error, refresh }
}
