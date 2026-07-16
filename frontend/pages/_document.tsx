import { Html, Head, Main, NextScript } from "next/document"

export default function Document() {
  return (
    <Html lang="bn" translate="no">
      <Head>
        <link rel="icon" href="/icon.svg" />
        <link rel="apple-touch-icon" href="/apple-icon.png" />
        <meta name="theme-color" content="#1e3a8a" />
        <meta
          name="description"
          content="বাংলাদেশের স্কুল বোর্ড বই ভিত্তিক AI শিক্ষা সহায়ক — শিক্ষার্থী, শিক্ষক ও প্রশাসকদের জন্য প্রশ্নোত্তর, বই পড়া ও পরীক্ষা তৈরির প্ল্যাটফর্ম।"
        />
        <meta property="og:title" content="Academic Helper" />
        <meta
          property="og:description"
          content="বাংলাদেশের স্কুল বোর্ড বই ভিত্তিক AI শিক্ষা সহায়ক প্ল্যাটফর্ম।"
        />
        <meta property="og:type" content="website" />
        <meta property="og:image" content="/icon.svg" />
        {/* The whole UI is already Bengali — disable Google Translate. Its DOM
            mutation of text nodes otherwise crashes React on re-render
            ("Failed to execute 'removeChild'/'insertBefore' on 'Node'"),
            blanking the screen after an interaction. */}
        <meta name="google" content="notranslate" />
      </Head>
      <body className="antialiased notranslate" suppressHydrationWarning>
        <Main />
        <NextScript />
      </body>
    </Html>
  )
}
