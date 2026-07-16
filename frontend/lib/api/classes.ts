import { apiRequest } from "@/lib/http"
import type { ClassInfo } from "@/lib/types"

export const classesApi = {
  list() {
    return apiRequest<{ classes: ClassInfo[] }>({
      method: "GET",
      url: "/classes",
    })
  },
}
