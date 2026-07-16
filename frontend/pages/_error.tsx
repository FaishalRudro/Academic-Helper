import type { NextPageContext } from "next"
import Head from "next/head"
import { BrandMark } from "@/components/brand-mark"
import { Button } from "@/components/ui/button"
import { AlertTriangle } from "lucide-react"

type Props = { statusCode?: number }

/**
 * Root-level fallback for errors that occur outside any per-view
 * <ErrorBoundary> (e.g. during SSR, or in _app/_document). Without this,
 * Next.js falls back to its own unstyled default error page.
 */
function ErrorPage({ statusCode }: Props) {
  return (
    <>
      <Head>
        <title>An error occurred — Academic Helper</title>
      </Head>
      <main className="relative min-h-dvh overflow-hidden bg-gradient-to-b from-[#eef1f8] via-[#c7d2fe] to-white flex items-center justify-center px-6 py-8">
        <div className="w-full max-w-xl text-center">
          <div className="mb-8 flex flex-col items-center">
            <BrandMark size={64} />
            <p className="mt-3 text-sm text-gray-700">Academic Helper</p>
          </div>
          <div className="rounded-2xl border-2 border-white/60 bg-white/30 p-10 sm:p-14 shadow-xl backdrop-blur-2xl">
            <span className="inline-flex size-16 items-center justify-center rounded-full bg-[#FFEAE5] text-destructive mb-4">
              <AlertTriangle className="size-8" />
            </span>
            <h1 className="font-heading text-2xl font-bold text-gray-800">
              {statusCode ? `${statusCode} — কিছু একটা সমস্যা হয়েছে` : "কিছু একটা সমস্যা হয়েছে"}
            </h1>
            <p className="mt-2 text-sm text-gray-700">
              দুঃখিত, একটা অপ্রত্যাশিত সমস্যা হয়েছে। পৃষ্ঠাটি রিফ্রেশ করে আবার চেষ্টা করুন।
            </p>
            <Button
              type="button"
              className="mt-6 h-11 w-full rounded-xl text-base bg-[#1e3a8a] hover:bg-[#1e3a8a]/90 cursor-pointer"
              onClick={() => window.location.assign("/")}
            >
              হোমপেজে যাও
            </Button>
          </div>
        </div>
      </main>
    </>
  )
}

ErrorPage.getInitialProps = ({ res, err }: NextPageContext) => {
  const statusCode = res ? res.statusCode : err ? err.statusCode : 404
  return { statusCode }
}

export default ErrorPage
