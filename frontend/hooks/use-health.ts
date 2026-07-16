import { useCallback, useEffect, useState } from "react"
import { healthApi } from "@/lib/api/health"
import type { ServerState } from "@/lib/app-types"

export function useHealth(enabled: boolean) {
  const [serverState, setServerState] = useState<ServerState>("checking")

  const loadHealth = useCallback(async () => {
    setServerState("checking")

    try {
      await healthApi.check()
      setServerState("online")
    } catch {
      setServerState("offline")
    }
  }, [])

  useEffect(() => {
    if (!enabled) {
      setServerState("checking")
      return
    }

    loadHealth()
  }, [enabled, loadHealth])

  // Re-poll while offline so a transient failure doesn't permanently disable
  // the composer. Once the backend recovers, serverState flips to "online" and
  // the interval is cleared.
  useEffect(() => {
    if (!enabled || serverState !== "offline") return

    const timer = setInterval(() => {
      loadHealth()
    }, 30000)

    return () => clearInterval(timer)
  }, [enabled, serverState, loadHealth])

  return {
    serverState,
    refreshHealth: loadHealth,
  }
}
