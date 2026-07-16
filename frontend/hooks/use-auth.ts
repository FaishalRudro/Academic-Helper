import { useCallback, useEffect, useState } from "react"
import { authApi } from "@/lib/api/auth"
import { usersApi } from "@/lib/api/users"
import { getApiErrorMessage } from "@/lib/http"
import type { AuthSession, UserCreate, UserLogin, VerifyOTP } from "@/lib/types"

// No token is ever stored here — it lives only in the httpOnly cookie set by
// app/api/auth/login. Session restore just asks the backend (via the cookie)
// who the current user is; there is nothing else to persist.

export function useAuth() {
  const [session, setSession] = useState<AuthSession | null>(null)
  const [isRestoring, setIsRestoring] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isVerifying, setIsVerifying] = useState(false)
  const [isResending, setIsResending] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    async function restoreSession() {
      try {
        const freshUser = await usersApi.getMe()
        setSession({ user: freshUser })
      } catch {
        // No valid cookie/session — stay logged out. Network blips just mean
        // the user has to log in again; there's no client-held token to fall
        // back on to distinguish "offline" from "logged out" anymore.
        setSession(null)
      } finally {
        setIsRestoring(false)
      }
    }

    restoreSession()
  }, [])

  const login = useCallback(async (payload: UserLogin) => {
    setError("")
    setIsSubmitting(true)

    try {
      const { user } = await authApi.login(payload)
      const nextSession: AuthSession = { user }
      setSession(nextSession)
      return nextSession
    } catch (error) {
      const message = getApiErrorMessage(error)
      setError(message)
      throw error
    } finally {
      setIsSubmitting(false)
    }
  }, [])

  const signup = useCallback(async (payload: UserCreate) => {
    setError("")
    setIsSubmitting(true)

    try {
      const response = await authApi.signup(payload)
      return response
    } catch (error) {
      const message = getApiErrorMessage(error)
      setError(message)
      throw error
    } finally {
      setIsSubmitting(false)
    }
  }, [])

  const verifyOtp = useCallback(async (payload: VerifyOTP) => {
    setError("")
    setIsVerifying(true)

    try {
      return await authApi.verifyOtp(payload)
    } catch (error) {
      const message = getApiErrorMessage(error)
      setError(message)
      throw error
    } finally {
      setIsVerifying(false)
    }
  }, [])

  const resendOtp = useCallback(async (email: string) => {
    setError("")
    setIsResending(true)

    try {
      const response = await authApi.resendOtp({ email })
      return response
    } catch (error) {
      const message = getApiErrorMessage(error)
      setError(message)
      throw error
    } finally {
      setIsResending(false)
    }
  }, [])

  const logout = useCallback(() => {
    setSession(null)
    setError("")
    // Best-effort: clears the httpOnly cookie and blacklists the token
    // server-side. Local state is already cleared above regardless of
    // whether this call succeeds.
    authApi.logout().catch(() => {})
  }, [])

  const forgotPassword = useCallback(async (email: string) => {
    setError("")
    setIsSubmitting(true)

    try {
      const response = await usersApi.forgotPassword({ email })
      return response
    } catch (error) {
      const message = getApiErrorMessage(error)
      setError(message)
      throw error
    } finally {
      setIsSubmitting(false)
    }
  }, [])

  const fetchSession = useCallback(async () => {
    try {
      const freshUser = await usersApi.getMe()
      setSession((prev) => (prev ? { ...prev, user: freshUser } : prev))
    } catch (err) {
      // Ignored
    }
  }, [])

  return {
    session,
    isRestoring,
    isSubmitting,
    isVerifying,
    isResending,
    error,
    clearError: () => setError(""),
    login,
    signup,
    verifyOtp,
    resendOtp,
    logout,
    forgotPassword,
    fetchSession,
  }
}
