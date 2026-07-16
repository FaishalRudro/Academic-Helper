import { useState } from "react"
import { useClasses } from "@/hooks/use-classes"
import { useLanguage } from "@/lib/language-context"
import type { ClassInfo } from "@/lib/types"
import { cn } from "@/lib/utils"
import { BrandMark } from "@/components/brand-mark"

type ClassSelectProps = {
  /** Currently selected class value (to highlight). */
  current?: string | null
  /** Called with the chosen class value; should persist + refresh. */
  onSelect: (value: string) => Promise<void> | void
  /** Full-screen onboarding vs. compact (in-dialog) layout. */
  variant?: "onboarding" | "compact"
}

/**
 * Class picker for students. Shows the classes that actually have books
 * (dynamic — new classes appear as admins ingest them). Used both as the
 * first-login onboarding screen and inside Settings to switch class.
 */
export function ClassSelect({ current, onSelect, variant = "onboarding" }: ClassSelectProps) {
  const { classes, isLoading, error } = useClasses(true)
  const { language } = useLanguage()
  const [saving, setSaving] = useState<string | null>(null)

  const label = (c: ClassInfo) => (language === "bn" ? c.label_bn : c.label_en)

  async function choose(value: string) {
    if (saving) return
    setSaving(value)
    try {
      await onSelect(value)
    } finally {
      setSaving(null)
    }
  }

  const heading = language === "bn" ? "তোমার শ্রেণি নির্বাচন করো" : "Select your class"
  const sub =
    language === "bn"
      ? "তুমি যে শ্রেণিতে পড়ো সেটি বেছে নাও — তোমার সব প্রশ্নের উত্তর শুধু সেই শ্রেণির বই থেকে আসবে।"
      : "Pick the class you study in — all your answers will come only from that class's books."

  const grid = (
    <div className="w-full">
      {error ? (
        <p className="mb-4 text-center text-sm text-destructive">{error}</p>
      ) : null}
      {isLoading ? (
        <p className="text-center text-sm text-muted-foreground">
          {language === "bn" ? "লোড হচ্ছে…" : "Loading…"}
        </p>
      ) : classes.length === 0 ? (
        <p className="text-center text-sm text-muted-foreground">
          {language === "bn" ? "এখনো কোনো শ্রেণির বই যোগ করা হয়নি।" : "No class books have been added yet."}
        </p>
      ) : (
        <div className={cn("grid gap-3", variant === "onboarding" ? "grid-cols-2 sm:grid-cols-3" : "grid-cols-2")}>
          {classes.map((c) => {
            const active = current === c.value
            const busy = saving === c.value
            return (
              <button
                key={c.value}
                type="button"
                disabled={Boolean(saving)}
                onClick={() => choose(c.value)}
                className={cn(
                  "group flex flex-col items-center justify-center gap-1 rounded-2xl border p-4 text-center transition",
                  "hover:border-primary hover:bg-primary/5 focus:outline-none focus:ring-2 focus:ring-primary/40",
                  active ? "border-primary bg-primary/10" : "border-border bg-card",
                  saving && !busy && "opacity-50",
                )}
              >
                <span className="text-lg font-semibold text-foreground">{label(c)}</span>
                <span className="text-xs text-muted-foreground">
                  {busy
                    ? language === "bn" ? "সংরক্ষণ হচ্ছে…" : "Saving…"
                    : `${c.book_count} ${language === "bn" ? "টি বই" : "books"}`}
                </span>
              </button>
            )
          })}
        </div>
      )}
    </div>
  )

  if (variant === "compact") return grid

  return (
    <div className="flex min-h-dvh w-full items-center justify-center bg-background p-6">
      <div className="w-full max-w-2xl rounded-3xl border border-border bg-card p-8 shadow-sm">
        <div className="mb-6 flex flex-col items-center gap-3 text-center">
          <BrandMark />
          <h1 className="text-2xl font-bold text-foreground">{heading}</h1>
          <p className="max-w-md text-sm text-muted-foreground">{sub}</p>
        </div>
        {grid}
      </div>
    </div>
  )
}
