import { useEffect, useState } from "react"
import { GraduationCap, BookOpen, ChevronDown, Check } from "lucide-react"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useClasses } from "@/hooks/use-classes"
import { useLanguage } from "@/lib/language-context"
import { booksApi } from "@/lib/api/books"
import type { AuthSession, BookInfo } from "@/lib/types"
import { cn } from "@/lib/utils"

type ScopeBarProps = {
  session: AuthSession
  /** Staff (teacher/admin) class filter; null = all classes. */
  filterClass: string | null
  onChangeFilterClass: (value: string | null) => void
  /** Optional book narrowing within the effective class; null = all books. */
  selectedBookId: string | null
  onSelectBook: (id: string | null) => void
}

/**
 * Compact toolbar shown in the chat header:
 *  - Students: their current class (click to switch) + optional book within it.
 *  - Teachers/Admins: a class filter (or "all classes") + optional book.
 * Q&A is scoped to whatever is selected here.
 */
export function ScopeBar({
  session,
  filterClass,
  onChangeFilterClass,
  selectedBookId,
  onSelectBook,
}: ScopeBarProps) {
  const { classes } = useClasses(true)
  const { language } = useLanguage()
  const isStudent = session.user.role === "user"

  const effectiveClass = isStudent ? session.user.class_name || null : filterClass

  const [books, setBooks] = useState<BookInfo[]>([])
  const [loadingBooks, setLoadingBooks] = useState(false)

  useEffect(() => {
    let alive = true
    setLoadingBooks(true)
    booksApi
      .list(1, 100, effectiveClass || undefined)
      .then((res) => {
        if (alive) setBooks(res.books ?? [])
      })
      .catch(() => {
        if (alive) setBooks([])
      })
      .finally(() => {
        if (alive) setLoadingBooks(false)
      })
    return () => {
      alive = false
    }
  }, [effectiveClass])

  const classLabelOf = (value: string | null) => {
    if (!value) return language === "bn" ? "সব শ্রেণি" : "All classes"
    const c = classes.find((x) => x.value === value)
    if (!c) return value
    return language === "bn" ? c.label_bn : c.label_en
  }

  const selectedBookName =
    selectedBookId ? books.find((b) => b.book_id === selectedBookId)?.book_name : null
  const allBooksLabel = language === "bn" ? "সব বই" : "All books"

  const pill =
    "flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-xs font-medium text-foreground transition hover:bg-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-ring cursor-pointer max-w-[45vw] sm:max-w-[220px]"

  const classPrefix = language === "bn" ? "শ্রেণি" : "Class"
  const bookPrefix = language === "bn" ? "বই" : "Book"
  const noBooksMsg = effectiveClass
    ? language === "bn"
      ? `${classLabelOf(effectiveClass)}-তে এখনো কোনো বই যোগ করা হয়নি।`
      : `No books in ${classLabelOf(effectiveClass)} yet.`
    : language === "bn" ? "কোনো বই নেই।" : "No books."

  return (
    <div className="flex items-center gap-2">
      {/* Class control */}
      {isStudent ? (
        /* Student: read-only badge (class chosen at onboarding; change via Settings). */
        <span
          className="flex items-center gap-1.5 rounded-full border border-primary/30 bg-primary/5 px-3 py-1.5 text-xs font-medium text-foreground max-w-[45vw] sm:max-w-[240px]"
          title={
            language === "bn"
              ? "উত্তর শুধু এই শ্রেণির বই থেকে আসবে। শ্রেণি পরিবর্তন করতে সেটিংসে যাও।"
              : "Answers come only from this class's books. Change class in Settings."
          }
        >
          <GraduationCap className="size-3.5 shrink-0 text-primary" />
          <span className="text-muted-foreground">{classPrefix}:</span>
          <span className="truncate font-semibold">{classLabelOf(effectiveClass)}</span>
        </span>
      ) : (
        /* Staff: OPTIONAL class filter (view-only; not a restriction). */
        <DropdownMenu>
          <DropdownMenuTrigger
            className={pill}
            title={
              language === "bn"
                ? "ঐচ্ছিক ফিল্টার — নির্দিষ্ট শ্রেণিতে সীমাবদ্ধ করতে। 'সব শ্রেণি' রাখলে সব বই থেকে উত্তর।"
                : "Optional filter — narrow to one class. 'All classes' searches every book."
            }
          >
            <GraduationCap className="size-3.5 shrink-0 text-primary" />
            <span className="text-muted-foreground">{classPrefix}:</span>
            <span className="truncate font-medium">{classLabelOf(effectiveClass)}</span>
            <ChevronDown className="size-3 shrink-0 text-muted-foreground" />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="max-h-[320px] w-60 overflow-y-auto">
            <div className="px-2 py-1.5 text-[11px] font-semibold text-muted-foreground">
              {language === "bn" ? "শ্রেণি ফিল্টার (ঐচ্ছিক)" : "Class filter (optional)"}
            </div>
            <DropdownMenuItem className="cursor-pointer" onClick={() => { onSelectBook(null); onChangeFilterClass(null) }}>
              <span className="flex-1">{language === "bn" ? "সব শ্রেণি" : "All classes"}</span>
              {!filterClass ? <Check className="size-4 text-primary" /> : null}
            </DropdownMenuItem>
            {classes.map((c) => (
              <DropdownMenuItem
                key={c.value}
                className="cursor-pointer"
                onClick={() => { onSelectBook(null); onChangeFilterClass(c.value) }}
              >
                <span className="flex-1 truncate">{language === "bn" ? c.label_bn : c.label_en}</span>
                <span className="ml-2 text-[10px] text-muted-foreground">{c.book_count}</span>
                {effectiveClass === c.value ? <Check className="ml-1 size-4 text-primary" /> : null}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      )}

      {/* Book control (optional narrowing within the effective class) */}
      <DropdownMenu>
        <DropdownMenuTrigger
          className={pill}
          disabled={loadingBooks}
          title={language === "bn" ? "নির্দিষ্ট একটি বইয়ে সীমাবদ্ধ করো (ঐচ্ছিক)" : "Narrow to a single book (optional)"}
        >
          <BookOpen className="size-3.5 shrink-0 text-primary" />
          <span className="text-muted-foreground">{bookPrefix}:</span>
          <span className="truncate font-medium">{selectedBookName || allBooksLabel}</span>
          <ChevronDown className="size-3 shrink-0 text-muted-foreground" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="max-h-[320px] w-72 overflow-y-auto">
          <div className="px-2 py-1.5 text-[11px] font-semibold text-muted-foreground">
            {language === "bn" ? "বই নির্বাচন (ঐচ্ছিক)" : "Choose a book (optional)"}
          </div>
          <DropdownMenuItem className="cursor-pointer" onClick={() => onSelectBook(null)}>
            <span className="flex-1">{allBooksLabel}</span>
            {!selectedBookId ? <Check className="size-4 text-primary" /> : null}
          </DropdownMenuItem>
          {books.length === 0 ? (
            <div className="px-2 py-2 text-xs text-muted-foreground">
              {noBooksMsg}
            </div>
          ) : (
            books.map((b) => (
              <DropdownMenuItem
                key={b.book_id}
                className="cursor-pointer"
                onClick={() => onSelectBook(b.book_id)}
              >
                <span className={cn("flex-1 truncate", selectedBookId === b.book_id && "font-semibold")}>
                  {b.book_name}
                </span>
                {selectedBookId === b.book_id ? <Check className="ml-1 size-4 text-primary" /> : null}
              </DropdownMenuItem>
            ))
          )}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}
