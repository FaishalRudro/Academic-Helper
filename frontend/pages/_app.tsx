import type { AppProps } from "next/app"
import { Inter, Plus_Jakarta_Sans, Hind_Siliguri, Geist_Mono } from "next/font/google"
import { AuthProvider } from "@/lib/auth-context"
import { LanguageProvider } from "@/lib/language-context"
import "@/app/globals.css"

// ── Google-Translate / DOM-mutation crash guard ──────────────────────────────
// Chrome's page translation (and some extensions) rewrite text nodes in place.
// React then tries to removeChild/insertBefore on nodes whose parent changed and
// throws a DOMException ("Failed to execute 'removeChild' on 'Node'…"), which
// unmounts the whole tree to a blank white screen after an interaction. This is
// the well-known workaround: make those two ops no-op instead of throwing when
// the node is no longer where React expects. Runs once, client-only.
if (typeof window !== "undefined" && !(window as unknown as { __domGuard?: boolean }).__domGuard) {
  ;(window as unknown as { __domGuard?: boolean }).__domGuard = true
  const proto = Node.prototype as unknown as {
    removeChild: <T extends Node>(child: T) => T
    insertBefore: <T extends Node>(node: T, ref: Node | null) => T
  }
  const _removeChild = proto.removeChild
  proto.removeChild = function <T extends Node>(this: Node, child: T): T {
    if (child.parentNode !== this) return child
    return _removeChild.call(this, child) as T
  }
  const _insertBefore = proto.insertBefore
  proto.insertBefore = function <T extends Node>(this: Node, node: T, ref: Node | null): T {
    if (ref && ref.parentNode !== this) return node
    return _insertBefore.call(this, node, ref) as T
  }
  const protoR = Node.prototype as unknown as { replaceChild: <T extends Node>(n: Node, old: T) => T }
  const _replaceChild = protoR.replaceChild
  protoR.replaceChild = function <T extends Node>(this: Node, newNode: Node, oldChild: T): T {
    if (oldChild.parentNode !== this) return oldChild
    return _replaceChild.call(this, newNode, oldChild) as T
  }
}

const inter = Inter({ variable: "--font-inter", subsets: ["latin"], display: "swap" })
const jakarta = Plus_Jakarta_Sans({ variable: "--font-jakarta", subsets: ["latin"], display: "swap" })
const bengali = Hind_Siliguri({
  variable: "--font-bengali",
  subsets: ["bengali", "latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
})
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] })

export default function App({ Component, pageProps }: AppProps) {
  return (
    <div
      suppressHydrationWarning
      className={`${inter.variable} ${jakarta.variable} ${bengali.variable} ${geistMono.variable} bg-background font-sans`}
    >
      <LanguageProvider>
        <AuthProvider>
          <Component {...pageProps} />
        </AuthProvider>
      </LanguageProvider>
    </div>
  )
}
