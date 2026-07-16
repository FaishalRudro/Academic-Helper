import { apiRequest } from "@/lib/http"
import type { UserResponse, UserRole } from "@/lib/types"

export type PaginatedUsers = { total: number; page: number; size: number; users: UserResponse[] }

export type ListUsersParams = {
  page?: number
  size?: number
  q?: string
  role?: UserRole
  class_name?: string
}

export const adminApi = {
  listUsers(params: ListUsersParams) {
    return apiRequest<PaginatedUsers>({ method: "GET", url: "/admin/users", params })
  },
  updateStatus(userId: number, isActive: boolean) {
    return apiRequest<UserResponse>({
      method: "PATCH", url: `/admin/users/${userId}/status`, data: { is_active: isActive },
    })
  },
  updateRole(userId: number, role: UserRole) {
    return apiRequest<UserResponse>({
      method: "PATCH", url: `/admin/users/${userId}/role`, data: { role },
    })
  },
  updateProfile(userId: number, data: { name?: string; class_name?: string | null }) {
    return apiRequest<UserResponse>({
      method: "PATCH", url: `/admin/users/${userId}/profile`, data,
    })
  },
  deleteUser(userId: number) {
    return apiRequest<{ detail: string }>({ method: "DELETE", url: `/admin/users/${userId}` })
  },
}
