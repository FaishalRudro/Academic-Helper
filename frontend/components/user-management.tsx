import { useEffect, useState, useCallback } from "react"
import { Users, Search, Loader2, ChevronLeft, ChevronRight, Pencil, Ban, CheckCircle2, Trash2, X, Check } from "lucide-react"
import { SectionShell } from "@/components/section-shell"
import { ConfirmDialog } from "@/components/confirm-dialog"
import { ClassSelect } from "@/components/class-select"
import { adminApi } from "@/lib/api/admin"
import { getApiErrorMessage } from "@/lib/http"
import { classLabel } from "@/lib/class-labels"
import type { AuthSession, UserResponse, UserRole } from "@/lib/types"
import { cn } from "@/lib/utils"

const ROLE_LABEL: Record<UserRole, string> = {
  user: "শিক্ষার্থী",
  teacher: "শিক্ষক",
  super_admin: "সুপার অ্যাডমিন",
}
const ROLE_PILL: Record<UserRole, string> = {
  user: "bg-primary/10 text-primary",
  teacher: "bg-warning/10 text-warning",
  super_admin: "bg-accent text-accent-foreground",
}

const SIZE = 20

export function UserManagement({
  session, onOpenMobileMenu, onOpenSettings, onLogout,
}: {
  session: AuthSession
  onOpenMobileMenu: () => void
  onOpenSettings: (tab: "profile" | "security") => void
  onLogout: () => void
}) {
  const [users, setUsers] = useState<UserResponse[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")

  const [q, setQ] = useState("")
  const [qInput, setQInput] = useState("")
  const [roleFilter, setRoleFilter] = useState<UserRole | "">("")

  const [editingUser, setEditingUser] = useState<UserResponse | null>(null)
  const [pendingDelete, setPendingDelete] = useState<UserResponse | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [busyId, setBusyId] = useState<number | null>(null)

  const totalPages = Math.max(1, Math.ceil(total / SIZE))

  const load = useCallback(async () => {
    setLoading(true); setError("")
    try {
      const res = await adminApi.listUsers({
        page, size: SIZE, q: q || undefined, role: roleFilter || undefined,
      })
      setUsers(res.users); setTotal(res.total)
    } catch (e) { setError(getApiErrorMessage(e) || "ব্যবহারকারীদের তালিকা লোড করা যায়নি।") }
    finally { setLoading(false) }
  }, [page, q, roleFilter])

  useEffect(() => { load() }, [load])

  function submitSearch(e: React.FormEvent) {
    e.preventDefault()
    setPage(1); setQ(qInput.trim())
  }

  async function toggleActive(u: UserResponse) {
    setBusyId(u.id); setError("")
    try {
      await adminApi.updateStatus(u.id, !u.is_active)
      await load()
    } catch (e) { setError(getApiErrorMessage(e) || "স্ট্যাটাস পরিবর্তন করা যায়নি।") }
    finally { setBusyId(null) }
  }

  async function confirmDelete() {
    if (!pendingDelete) return
    setDeleting(true); setError("")
    try {
      await adminApi.deleteUser(pendingDelete.id)
      setPendingDelete(null)
      await load()
    } catch (e) { setError(getApiErrorMessage(e) || "ব্যবহারকারী মুছে ফেলা যায়নি।") }
    finally { setDeleting(false) }
  }

  return (
    <SectionShell
      title="ব্যবহারকারী ব্যবস্থাপনা" subtitle="সব শিক্ষার্থী ও শিক্ষক এক জায়গায়" icon={<Users className="size-5" />}
      session={session} onOpenMobileMenu={onOpenMobileMenu} onOpenSettings={onOpenSettings} onLogout={onLogout}
    >
      <div className="mx-auto w-full max-w-6xl space-y-4">
        {error && <p className="rounded-xl border border-destructive/40 bg-destructive/5 px-4 py-2.5 text-sm text-destructive">{error}</p>}

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <form onSubmit={submitSearch} className="flex min-w-0 flex-1 items-center gap-2">
            <div className="relative min-w-0 flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <input
                value={qInput} onChange={(e) => setQInput(e.target.value)}
                placeholder="নাম বা ইমেইল দিয়ে খুঁজুন…"
                className="w-full rounded-xl border border-border bg-background py-2.5 pl-9 pr-3 text-sm outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20"
              />
            </div>
            <button type="submit" className="shrink-0 rounded-xl border border-border bg-card px-4 py-2.5 text-sm font-medium hover:bg-accent">খুঁজুন</button>
          </form>
          <div className="flex gap-2">
            {(["", "user", "teacher", "super_admin"] as const).map((r) => (
              <button key={r || "all"} onClick={() => { setPage(1); setRoleFilter(r) }}
                className={cn("shrink-0 rounded-full px-3 py-1.5 text-xs font-semibold transition",
                  roleFilter === r ? "bg-primary text-primary-foreground" : "border border-border text-muted-foreground hover:bg-accent")}>
                {r === "" ? "সবাই" : ROLE_LABEL[r]}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="grid place-items-center py-20 text-muted-foreground"><Loader2 className="size-6 animate-spin" /></div>
        ) : users.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-border bg-card/50 p-12 text-center">
            <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-primary/10 text-primary"><Users className="size-7" /></span>
            <p className="mt-4 text-base font-semibold">কোনো ব্যবহারকারী পাওয়া যায়নি</p>
            <p className="mt-1.5 text-sm text-muted-foreground">খোঁজ বা ফিল্টার পরিবর্তন করে আবার চেষ্টা করুন।</p>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-border bg-card shadow-sm">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  <th className="px-4 py-3">নাম</th>
                  <th className="px-4 py-3">ইমেইল</th>
                  <th className="px-4 py-3">ভূমিকা</th>
                  <th className="px-4 py-3">শ্রেণি</th>
                  <th className="px-4 py-3">স্ট্যাটাস</th>
                  <th className="px-4 py-3 text-right">অ্যাকশন</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id} className="border-b border-border last:border-0">
                    <td className="px-4 py-3 font-medium">{u.name}</td>
                    <td className="px-4 py-3 text-muted-foreground">{u.email}</td>
                    <td className="px-4 py-3">
                      <span className={cn("rounded-full px-2.5 py-0.5 text-[11px] font-semibold", ROLE_PILL[u.role])}>{ROLE_LABEL[u.role]}</span>
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">{u.class_name ? classLabel(u.class_name) : "—"}</td>
                    <td className="px-4 py-3">
                      {u.role === "super_admin" ? (
                        <span className="text-xs text-muted-foreground">—</span>
                      ) : (
                        <span className={cn("inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold",
                          u.is_active ? "bg-success/10 text-success" : "bg-muted text-muted-foreground")}>
                          {u.is_active ? "সক্রিয়" : "নিষ্ক্রিয়"}
                        </span>
                      )}
                      {!u.is_verified && <span className="ml-1.5 text-[11px] text-muted-foreground">(পাসওয়ার্ড সেটআপ বাকি)</span>}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-1.5">
                        {u.role !== "super_admin" && (
                          <>
                            <button onClick={() => setEditingUser(u)} title="এডিট করুন"
                              className="inline-flex size-8 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-accent hover:text-foreground">
                              <Pencil className="size-3.5" />
                            </button>
                            <button onClick={() => toggleActive(u)} disabled={busyId === u.id} title={u.is_active ? "নিষ্ক্রিয় করুন" : "সক্রিয় করুন"}
                              className="inline-flex size-8 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-50">
                              {busyId === u.id ? <Loader2 className="size-3.5 animate-spin" /> : u.is_active ? <Ban className="size-3.5" /> : <CheckCircle2 className="size-3.5" />}
                            </button>
                            <button onClick={() => setPendingDelete(u)} title="মুছে ফেলুন"
                              className="inline-flex size-8 items-center justify-center rounded-lg border border-destructive/30 text-destructive hover:bg-destructive/5">
                              <Trash2 className="size-3.5" />
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {total > 0 && (
          <div className="flex items-center justify-between text-sm text-muted-foreground">
            <p>মোট {total} জনের মধ্যে {(page - 1) * SIZE + 1}–{Math.min(page * SIZE, total)} দেখানো হচ্ছে</p>
            <div className="flex items-center gap-2">
              <button onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page <= 1}
                className="inline-flex size-8 items-center justify-center rounded-lg border border-border disabled:opacity-40"><ChevronLeft className="size-4" /></button>
              <span>{page} / {totalPages}</span>
              <button onClick={() => setPage((p) => Math.min(totalPages, p + 1))} disabled={page >= totalPages}
                className="inline-flex size-8 items-center justify-center rounded-lg border border-border disabled:opacity-40"><ChevronRight className="size-4" /></button>
            </div>
          </div>
        )}
      </div>

      {editingUser && (
        <EditUserDialog
          user={editingUser}
          onClose={() => setEditingUser(null)}
          onSaved={() => { setEditingUser(null); load() }}
        />
      )}

      <ConfirmDialog
        open={!!pendingDelete}
        onOpenChange={(open) => { if (!open) setPendingDelete(null) }}
        title="ব্যবহারকারী মুছে ফেলুন"
        description={pendingDelete ? `"${pendingDelete.name}" (${pendingDelete.email}) কে স্থায়ীভাবে মুছে ফেলা হবে — তার চ্যাট, পরীক্ষা এবং নোট সবকিছু সহ। এই কাজ ফিরিয়ে নেওয়া যাবে না।` : ""}
        onConfirm={confirmDelete}
        isLoading={deleting}
      />
    </SectionShell>
  )
}

function EditUserDialog({ user, onClose, onSaved }: { user: UserResponse; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(user.name)
  const [className, setClassName] = useState(user.class_name || "")
  const [role, setRole] = useState<UserRole>(user.role)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const [showClassPicker, setShowClassPicker] = useState(false)

  async function save() {
    if (name.trim().length < 2) { setError("নাম অন্তত ২ অক্ষরের হতে হবে।"); return }
    setSaving(true); setError("")
    try {
      if (name.trim() !== user.name || className !== (user.class_name || "")) {
        await adminApi.updateProfile(user.id, { name: name.trim(), class_name: className || null })
      }
      if (role !== user.role) {
        await adminApi.updateRole(user.id, role)
      }
      onSaved()
    } catch (e) { setError(getApiErrorMessage(e) || "সংরক্ষণ করা যায়নি।") }
    finally { setSaving(false) }
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4" onClick={onClose}>
      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-base font-bold">ব্যবহারকারী এডিট করুন</h3>
          <button onClick={onClose} className="inline-flex size-8 items-center justify-center rounded-lg text-muted-foreground hover:bg-accent"><X className="size-4" /></button>
        </div>

        {error && <p className="mb-3 rounded-xl border border-destructive/40 bg-destructive/5 px-3.5 py-2 text-sm text-destructive">{error}</p>}

        <div className="space-y-4">
          <div>
            <label className="mb-1.5 block text-sm font-semibold">নাম</label>
            <input value={name} onChange={(e) => setName(e.target.value)}
              className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20" />
          </div>

          <div>
            <label className="mb-1.5 block text-sm font-semibold">ভূমিকা</label>
            <div className="flex gap-2">
              {(["user", "teacher"] as const).map((r) => (
                <button key={r} type="button" onClick={() => setRole(r)}
                  className={cn("rounded-full px-3.5 py-1.5 text-xs font-semibold transition",
                    role === r ? "bg-primary text-primary-foreground" : "border border-border text-muted-foreground hover:bg-accent")}>
                  {ROLE_LABEL[r]}
                </button>
              ))}
            </div>
          </div>

          {role === "user" && (
            <div>
              <label className="mb-1.5 block text-sm font-semibold">শ্রেণি</label>
              {showClassPicker ? (
                <ClassSelect variant="compact" current={className || null} onSelect={(v) => { setClassName(v); setShowClassPicker(false) }} />
              ) : (
                <button type="button" onClick={() => setShowClassPicker(true)}
                  className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-left text-sm hover:bg-accent">
                  {className ? classLabel(className) : "শ্রেণি বেছে নিন"}
                </button>
              )}
            </div>
          )}
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <button onClick={onClose} className="rounded-xl border border-border px-4 py-2 text-sm font-medium hover:bg-accent">বাতিল</button>
          <button onClick={save} disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground hover:opacity-90 disabled:opacity-50">
            {saving ? <Loader2 className="size-4 animate-spin" /> : <Check className="size-4" />} সংরক্ষণ করুন
          </button>
        </div>
      </div>
    </div>
  )
}
