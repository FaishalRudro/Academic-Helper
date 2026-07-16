import { Component, type ReactNode } from "react"
import { AlertTriangle, RotateCcw } from "lucide-react"

type Props = { children: ReactNode; label?: string }
type State = { error: Error | null }

/**
 * Catches render/runtime errors in a view subtree so a single broken component
 * shows a readable fallback + retry instead of blanking the whole app to white.
 * Resettable: "আবার চেষ্টা করুন" clears the error and re-mounts the children.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: unknown) {
    // Surface the real cause in the console for debugging.
    console.error("ErrorBoundary caught:", this.props.label || "", error, info)
  }

  render() {
    if (this.state.error) {
      return (
        <div className="grid h-full min-h-0 place-items-center p-6">
          <div className="max-w-md rounded-2xl border border-destructive/30 bg-destructive/5 p-6 text-center">
            <span className="mx-auto grid size-12 place-items-center rounded-2xl bg-destructive/10 text-destructive">
              <AlertTriangle className="size-6" />
            </span>
            <p className="mt-4 text-base font-semibold text-foreground">কিছু একটা সমস্যা হয়েছে</p>
            <p className="mt-1.5 text-sm text-muted-foreground">
              এই অংশটি লোড করতে সমস্যা হচ্ছে। আবার চেষ্টা করুন বা পৃষ্ঠাটি রিফ্রেশ করুন।
            </p>
            <button
              onClick={() => this.setState({ error: null })}
              className="mt-5 inline-flex items-center gap-1.5 rounded-full bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90"
            >
              <RotateCcw className="size-4" /> আবার চেষ্টা করুন
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
