import { apiRequest } from "@/lib/http"
import type { WeaknessItem, Recommendation } from "@/lib/types"

export const assistantApi = {
  weakness() {
    return apiRequest<{ items: WeaknessItem[]; summary: { tracked: number; weak: number; ok: number; strong: number } }>({
      method: "GET", url: "/assistant/weakness",
    })
  },
  recommendations(limit = 5) {
    return apiRequest<{ recommendations: Recommendation[]; message?: string }>({
      method: "GET", url: "/assistant/recommendations", params: { limit },
    })
  },
}
