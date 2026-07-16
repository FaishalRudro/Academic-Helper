import { BrandMark } from "@/components/brand-mark"
import { Button } from "@/components/ui/button"
import { BookOpen, GraduationCap, Menu, MessageCircleQuestion, ShieldCheck, Sparkles, X } from "lucide-react"
import Link from "next/link"
import { useState } from "react"
import { useLanguage } from "@/lib/language-context"

type Language = "bn" | "en"

const translations = {
  bn: {
    tagline: "এআই চালিত Academic Helper",
    heroTitle: "বোর্ড বইয়ের যেকোনো প্রশ্নের",
    heroHighlight: " সঠিক উত্তর এখনই পান",
    heroDesc:
      "বাংলাদেশের সকল শ্রেণির বোর্ড বই থেকে নির্ভরযোগ্য তথ্য। প্রতিটি উত্তরের সাথে বই, অধ্যায় এবং পৃষ্ঠার রেফারেন্স পাবেন।",
    getStarted: "শুরু করুন",
    whyTitle: "কেন Academic Helper?",
    whyDesc: "আমাদের প্ল্যাটফর্ম শিক্ষার্থীদের পড়াশোনাকে সহজ এবং কার্যকর করে তোলে",
    feature1Title: "সহজে প্রশ্ন করুন",
    feature1Desc:
      "বাংলা বা ইংরেজিতে যেকোনো বিষয়ের প্রশ্ন করুন — গণিত, বিজ্ঞান, বাংলা, ইংরেজি সহ সকল বিষয়ে তাৎক্ষণিক উত্তর পান",
    feature2Title: "বইয়ের রেফারেন্স সহ",
    feature2Desc:
      "প্রতিটি উত্তরের সাথে কোন বই, কোন অধ্যায় থেকে তথ্যটি নেওয়া হয়েছে তা স্পষ্টভাবে উল্লেখ থাকে",
    feature3Title: "শিক্ষক যাচাইকৃত",
    feature3Desc:
      "শিক্ষকরা উত্তর যাচাই করতে পারেন এবং প্রয়োজনে সংশোধন করতে পারেন — নির্ভরযোগ্য শিক্ষা নিশ্চিত করতে",
    howTitle: "কীভাবে কাজ করে",
    howDesc: "মাত্র তিনটি সহজ ধাপে আপনার প্রশ্নের উত্তর পান",
    step1: "অ্যাকাউন্ট তৈরি করুন",
    step1Desc: "বিনামূল্যে সাইন আপ করুন এবং ইমেইল যাচাই করুন",
    step2: "প্রশ্ন জিজ্ঞাসা করুন",
    step2Desc: "আপনার বিষয় ও প্রশ্ন বাংলা বা ইংরেজিতে লিখুন",
    step3: "উত্তর পান",
    step3Desc: "বইয়ের রেফারেন্স সহ বিস্তারিত এবং নির্ভরযোগ্য উত্তর পান",
    footerDesc: "বাংলাদেশের শিক্ষার্থীদের জন্য বোর্ড বইভিত্তিক নির্ভরযোগ্য শিক্ষা সহায়ক",
  },
  en: {
    tagline: "AI-Powered Academic Helper",
    heroTitle: "Instant Answers from",
    heroHighlight: " Bangladesh Board Books",
    heroDesc:
      "Reliable information from all class board books of Bangladesh. Every answer comes with book, chapter, and section references.",
    getStarted: "Get Started",
    whyTitle: "Why Academic Helper?",
    whyDesc: "Our platform makes studying easier and more effective for students",
    feature1Title: "Ask Any Question",
    feature1Desc:
      "Ask questions in Bengali or English — Math, Science, Bangla, English and all other subjects answered instantly",
    feature2Title: "With Book References",
    feature2Desc:
      "Every answer clearly states which book and chapter the information is sourced from",
    feature3Title: "Teacher Verified",
    feature3Desc:
      "Teachers can review and verify answers — ensuring reliable and accurate educational content",
    howTitle: "How It Works",
    howDesc: "Get answers to your questions in just three simple steps",
    step1: "Create Account",
    step1Desc: "Sign up for free and verify your email",
    step2: "Ask Questions",
    step2Desc: "Write your subject and question in Bengali or English",
    step3: "Get Answers",
    step3Desc: "Receive detailed and reliable answers with book references",
    footerDesc: "A reliable board-book-based educational assistant for students in Bangladesh",
  },
}

export function LandingPage() {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const { language, setLanguage } = useLanguage()

  const t = translations[language]

  return (
    <div className="min-h-screen bg-gradient-to-b from-[#eef1f8] to-white">
      {/* ── Header ── */}
      <header className="sticky top-0 z-50 border-b border-gray-200 bg-white/80 backdrop-blur-lg">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 md:px-6 md:py-4">
          {/* Logo */}
          <div className="flex items-center gap-2 md:gap-3">
            <BrandMark size={32} className="md:hidden" />
            <BrandMark size={40} className="hidden md:block" />
            <div className="leading-tight">
              <p className="text-[10px] text-gray-500 md:text-xs">Academic Helper</p>
              <p className="font-heading text-sm font-bold text-gray-900 md:text-base">
                Academic Helper
              </p>
            </div>
          </div>

          {/* Desktop nav */}
          <nav className="hidden items-center gap-4 md:flex">
            <div className="flex h-10 items-center gap-1 rounded-lg border-2 border-gray-200 p-1">
              <button
                onClick={() => setLanguage("bn")}
                className={`cursor-pointer rounded px-3 py-1.5 text-sm font-medium transition ${
                  language === "bn"
                    ? "bg-[#1e3a8a] text-white"
                    : "text-gray-600 hover:text-gray-900"
                }`}
              >
                বাংলা
              </button>
              <button
                onClick={() => setLanguage("en")}
                className={`cursor-pointer rounded px-3 py-1.5 text-sm font-medium transition ${
                  language === "en"
                    ? "bg-[#1e3a8a] text-white"
                    : "text-gray-600 hover:text-gray-900"
                }`}
              >
                English
              </button>
            </div>
            <Link href="/login">
              <Button
                size="lg"
                className="h-10 cursor-pointer rounded-lg bg-[#1e3a8a] px-5 text-sm font-semibold shadow-md transition-all hover:scale-105 hover:bg-[#1e3a8a]/90 hover:shadow-lg"
              >
                {t.getStarted}
              </Button>
            </Link>
          </nav>

          {/* Mobile hamburger */}
          <button
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            className="cursor-pointer p-2 text-gray-700 transition hover:text-[#1e3a8a] md:hidden"
          >
            {mobileMenuOpen ? <X className="size-6" /> : <Menu className="size-6" />}
          </button>
        </div>

        {/* Mobile nav drawer */}
        {mobileMenuOpen && (
          <div className="border-t border-gray-200 bg-white shadow-lg md:hidden">
            <nav className="flex flex-col divide-y divide-gray-100 px-4 py-4">
              <div className="pb-3">
                <div className="flex items-center gap-1 rounded-lg border-2 border-gray-200 p-1">
                  <button
                    onClick={() => setLanguage("bn")}
                    className={`flex-1 cursor-pointer rounded px-3 py-2 text-sm font-medium transition ${
                      language === "bn" ? "bg-[#1e3a8a] text-white" : "text-gray-600"
                    }`}
                  >
                    বাংলা
                  </button>
                  <button
                    onClick={() => setLanguage("en")}
                    className={`flex-1 cursor-pointer rounded px-3 py-2 text-sm font-medium transition ${
                      language === "en" ? "bg-[#1e3a8a] text-white" : "text-gray-600"
                    }`}
                  >
                    English
                  </button>
                </div>
              </div>
              <div className="pt-3">
                <Link href="/login" onClick={() => setMobileMenuOpen(false)}>
                  <Button
                    size="lg"
                    className="w-full cursor-pointer rounded-lg bg-[#1e3a8a] text-sm font-semibold hover:bg-[#1e3a8a]/90"
                  >
                    {t.getStarted}
                  </Button>
                </Link>
              </div>
            </nav>
          </div>
        )}
      </header>

      {/* ── Hero ── */}
      <section className="relative overflow-hidden bg-gradient-to-b from-[#eef1f8] via-[#c7d2fe] to-white px-4 py-14 md:px-6 md:py-28">
        {/* subtle dot pattern */}
        <div className="pointer-events-none absolute inset-0 opacity-20">
          <svg width="100%" height="100%" className="absolute">
            <defs>
              <pattern
                id="dot-pattern"
                x="0"
                y="0"
                width="60"
                height="60"
                patternUnits="userSpaceOnUse"
              >
                <circle cx="30" cy="30" r="1.5" fill="#1e3a8a" opacity="0.4" />
              </pattern>
            </defs>
            <rect width="100%" height="100%" fill="url(#dot-pattern)" />
          </svg>
        </div>

        <div className="relative mx-auto max-w-4xl text-center">
          {/* Badge */}
          <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-[#1e3a8a]/30 bg-[#1e3a8a]/10 px-4 py-1.5 md:mb-7">
            <Sparkles className="size-4 text-[#1e3a8a]" />
            <span className="text-xs font-semibold text-gray-700 md:text-sm">{t.tagline}</span>
          </div>

          <h1 className="mx-auto mb-5 max-w-3xl font-heading text-3xl font-extrabold leading-tight text-gray-900 md:mb-7 md:text-5xl lg:text-6xl">
            {t.heroTitle}
            <span className="text-[#1e3a8a]">{t.heroHighlight}</span>
          </h1>

          <p className="mx-auto mb-10 max-w-2xl text-base leading-relaxed text-gray-600 md:mb-14 md:text-lg">
            {t.heroDesc}
          </p>

          <Link href="/login">
            <Button
              size="lg"
              className="h-12 cursor-pointer rounded-xl bg-[#1e3a8a] px-8 text-base font-semibold shadow-lg transition-all hover:scale-105 hover:bg-[#1e3a8a]/90 hover:shadow-xl"
            >
              {t.getStarted}
            </Button>
          </Link>
        </div>
      </section>

      {/* ── Features ── */}
      <section id="features" className="bg-white px-4 py-14 md:px-6 md:py-24">
        <div className="mx-auto max-w-6xl">
          <div className="mb-10 text-center md:mb-16">
            <h2 className="mb-3 font-heading text-3xl font-bold text-gray-900 md:text-4xl">
              {t.whyTitle}
            </h2>
            <p className="mx-auto max-w-2xl text-base text-gray-600 md:text-lg">{t.whyDesc}</p>
          </div>

          <div className="grid gap-6 md:grid-cols-3 md:gap-8">
            {/* Feature 1 */}
            <div className="rounded-2xl border border-gray-200 bg-gradient-to-br from-[#eef1f8] to-white p-7 shadow-md transition hover:shadow-lg">
              <div className="mb-4 inline-flex size-13 items-center justify-center rounded-xl bg-[#1e3a8a]/15">
                <MessageCircleQuestion className="size-7 text-[#1e3a8a]" />
              </div>
              <h3 className="mb-2 font-heading text-lg font-bold text-gray-900">
                {t.feature1Title}
              </h3>
              <p className="text-sm leading-relaxed text-gray-600">{t.feature1Desc}</p>
            </div>

            {/* Feature 2 */}
            <div className="rounded-2xl border border-gray-200 bg-gradient-to-br from-[#eef1f8] to-white p-7 shadow-md transition hover:shadow-lg">
              <div className="mb-4 inline-flex size-13 items-center justify-center rounded-xl bg-[#1e3a8a]/15">
                <BookOpen className="size-7 text-[#1e3a8a]" />
              </div>
              <h3 className="mb-2 font-heading text-lg font-bold text-gray-900">
                {t.feature2Title}
              </h3>
              <p className="text-sm leading-relaxed text-gray-600">{t.feature2Desc}</p>
            </div>

            {/* Feature 3 */}
            <div className="rounded-2xl border border-gray-200 bg-gradient-to-br from-[#eef1f8] to-white p-7 shadow-md transition hover:shadow-lg">
              <div className="mb-4 inline-flex size-13 items-center justify-center rounded-xl bg-[#1e3a8a]/15">
                <ShieldCheck className="size-7 text-[#1e3a8a]" />
              </div>
              <h3 className="mb-2 font-heading text-lg font-bold text-gray-900">
                {t.feature3Title}
              </h3>
              <p className="text-sm leading-relaxed text-gray-600">{t.feature3Desc}</p>
            </div>
          </div>
        </div>
      </section>

      {/* ── How It Works ── */}
      <section
        id="how-it-works"
        className="bg-gradient-to-b from-white to-[#eef1f8] px-4 py-14 md:px-6 md:py-24"
      >
        <div className="mx-auto max-w-6xl">
          <div className="mb-10 text-center md:mb-16">
            <h2 className="mb-3 font-heading text-3xl font-bold text-gray-900 md:text-4xl">
              {t.howTitle}
            </h2>
            <p className="mx-auto max-w-2xl text-base text-gray-600 md:text-lg">{t.howDesc}</p>
          </div>

          <div className="grid gap-10 md:grid-cols-3 md:gap-12">
            {[
              { num: language === "bn" ? "১" : "1", title: t.step1, desc: t.step1Desc },
              { num: language === "bn" ? "২" : "2", title: t.step2, desc: t.step2Desc },
              { num: language === "bn" ? "৩" : "3", title: t.step3, desc: t.step3Desc },
            ].map((step) => (
              <div key={step.num} className="flex flex-col items-center text-center">
                <div className="mb-5 flex size-16 items-center justify-center rounded-full bg-[#1e3a8a] text-2xl font-bold text-white shadow-md">
                  {step.num}
                </div>
                <h3 className="mb-2 font-heading text-lg font-bold text-gray-900">{step.title}</h3>
                <p className="text-sm leading-relaxed text-gray-600">{step.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── CTA Banner ── */}
      <section className="bg-[#1e3a8a] px-4 py-14 md:px-6 md:py-20">
        <div className="mx-auto max-w-2xl text-center">
          <GraduationCap className="mx-auto mb-4 size-12 text-white/80" />
          <h2 className="mb-4 font-heading text-2xl font-bold text-white md:text-3xl">
            {language === "bn"
              ? "আজই শুরু করুন — বিনামূল্যে"
              : "Start Today — It's Free"}
          </h2>
          <p className="mb-8 text-sm leading-relaxed text-blue-100 md:text-base">
            {language === "bn"
              ? "বাংলাদেশের হাজার হাজার শিক্ষার্থী ইতিমধ্যে Academic Helper ব্যবহার করে পড়াশোনা সহজ করে নিচ্ছে।"
              : "Thousands of students across Bangladesh are already using Academic Helper to make studying easier."}
          </p>
          <Link href="/login">
            <Button
              size="lg"
              className="h-12 cursor-pointer rounded-xl bg-white px-8 text-base font-semibold text-[#1e3a8a] shadow-lg transition-all hover:scale-105 hover:bg-gray-50"
            >
              {t.getStarted}
            </Button>
          </Link>
        </div>
      </section>

      {/* ── Footer ── */}
      <footer className="bg-gray-900 px-6 py-12 text-gray-300">
        <div className="mx-auto max-w-6xl">
          <div className="flex items-center gap-3">
            <BrandMark size={34} />
            <div className="leading-tight">
              <p className="text-xs text-gray-500">Academic Helper</p>
              <p className="font-heading text-sm font-bold text-white">Academic Helper</p>
            </div>
          </div>
          <p className="mt-3 max-w-md text-sm text-gray-400">{t.footerDesc}</p>

          <div className="mt-10 border-t border-gray-800 pt-8 text-center text-xs text-gray-500">
            <p>© {new Date().getFullYear()} Academic Helper. All rights reserved.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
