import type { ReactNode } from "react"
import { Menu, User, Settings, LogOut, ChevronDown, Mail } from "lucide-react"
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem,
  DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import type { AuthSession } from "@/lib/types"

type SectionShellProps = {
  title: string
  subtitle?: string
  icon?: ReactNode
  session: AuthSession
  onOpenMobileMenu: () => void
  onOpenSettings: (tab: "profile" | "security") => void
  onLogout: () => void
  headerExtra?: ReactNode
  children: ReactNode
}

/**
 * Shared page frame for the new sections (reading / notebook / exams /
 * assistant): a consistent top bar (mobile menu + title + user dropdown) and a
 * scrollable content area — so every section matches the chat look & feel.
 */
export function SectionShell({
  title, subtitle, icon, session, onOpenMobileMenu, onOpenSettings, onLogout, headerExtra, children,
}: SectionShellProps) {
  return (
    <section className="relative flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-background">
      <header className="flex h-[72px] shrink-0 items-center justify-between gap-3 border-b border-border bg-card px-4 shadow-sm md:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="inline-flex size-9 items-center justify-center rounded-lg border border-border text-muted-foreground lg:hidden"
            aria-label="মেনু খুলুন"
          >
            <Menu className="size-5" />
          </button>
          <div className="flex min-w-0 items-center gap-2.5">
            {icon ? <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary">{icon}</span> : null}
            <div className="min-w-0">
              <h1 className="truncate font-heading text-base font-bold leading-tight md:text-lg">{title}</h1>
              {subtitle ? <p className="truncate text-xs text-muted-foreground">{subtitle}</p> : null}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {headerExtra}
          <DropdownMenu>
            <DropdownMenuTrigger className="flex items-center gap-2 rounded-full border border-border bg-card py-1.5 pl-1.5 pr-3 text-sm font-medium transition hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring cursor-pointer">
              <span className="inline-flex size-6 items-center justify-center rounded-full bg-primary font-semibold text-primary-foreground text-xs">
                {session.user.name.slice(0, 1).toUpperCase()}
              </span>
              <span className="hidden md:inline-block max-w-[100px] truncate text-foreground">{session.user.name}</span>
              <ChevronDown className="size-3.5 text-muted-foreground" />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-56">
              <DropdownMenuGroup>
                <DropdownMenuLabel className="font-normal">
                  <div className="flex flex-col space-y-0.5">
                    <p className="text-sm font-semibold leading-none">{session.user.name}</p>
                    <p className="text-xs leading-none text-muted-foreground pt-1 flex items-center gap-1.5">
                      <Mail className="size-3" />{session.user.email}
                    </p>
                  </div>
                </DropdownMenuLabel>
              </DropdownMenuGroup>
              <DropdownMenuSeparator />
              <DropdownMenuItem className="cursor-pointer h-9" onClick={() => onOpenSettings("profile")}>
                <User className="mr-2.5 size-4" /><span>প্রোফাইল</span>
              </DropdownMenuItem>
              <DropdownMenuItem className="cursor-pointer h-9" onClick={() => onOpenSettings("security")}>
                <Settings className="mr-2.5 size-4" /><span>সেটিংস</span>
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem className="cursor-pointer h-9 text-destructive focus:bg-destructive/10 focus:text-destructive" onClick={onLogout}>
                <LogOut className="mr-2.5 size-4" /><span>লগআউট</span>
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </header>

      {/* transform-gpu / translateZ(0): force this scroll container onto its own
          stable GPU layer. Without it, some Chrome/Linux GPU drivers fail to
          repaint the scrolled content after a React re-render (e.g. selecting an
          MCQ option), leaving the area blank though the DOM is intact. */}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 [transform:translateZ(0)] md:px-6">{children}</div>
    </section>
  )
}
