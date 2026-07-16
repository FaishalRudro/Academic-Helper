import { apiRequest } from "@/lib/http"
import type { AcceptInvite, TeacherCreate, ResendOTP, UserCreate, UserLogin, UserResponse, VerifyOTP } from "@/lib/types"

type EmptyResponse = Record<string, never>

// Login/logout deliberately do NOT go through apiRequest's /api/backend proxy
// — they hit dedicated same-origin Next.js routes (app/api/auth/login|logout)
// that talk to the real backend server-side and manage the JWT as an
// httpOnly cookie, so the token never appears in a response body the
// browser's JS can read.
async function postAuthRoute<T>(path: "/api/auth/login" | "/api/auth/logout", data?: unknown): Promise<T> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: data !== undefined ? JSON.stringify(data) : undefined,
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    throw Object.assign(new Error(payload?.detail || "Request failed."), {
      isAxiosError: true,
      response: { status: response.status, data: payload },
    })
  }
  return payload as T
}

export const authApi = {
  signup(payload: UserCreate) {
    return apiRequest<string>({
      method: "POST",
      url: "/auth/signup",
      data: payload,
    })
  },

  resendOtp(payload: ResendOTP) {
    return apiRequest<string>({
      method: "POST",
      url: "/auth/resend-otp",
      data: payload,
    })
  },

  verifyOtp(payload: VerifyOTP) {
    return apiRequest<UserResponse>({
      method: "POST",
      url: "/auth/verify-otp",
      data: payload,
    })
  },

  login(payload: UserLogin) {
    return postAuthRoute<{ token_type: string; user: UserResponse }>("/api/auth/login", payload)
  },

  logout() {
    return postAuthRoute<{ detail: string }>("/api/auth/logout")
  },

  createTeacher(payload: TeacherCreate) {
    return apiRequest<UserResponse>({
      method: "POST",
      url: "/auth/create-Teacher",
      data: payload,
    })
  },

  acceptInvite(payload: AcceptInvite) {
    return apiRequest<string>({
      method: "POST",
      url: "/auth/accept-invite",
      data: payload,
    })
  },
}
