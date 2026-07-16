import { useEffect, useRef, useState } from "react"
import { FormattedContent } from "@/lib/format"

export function StreamingAnswer({
  shouldStream,
  text,
  onDone,
}: {
  shouldStream: boolean
  text: string
  onDone: () => void
}) {
  const [visibleText, setVisibleText] = useState(shouldStream ? "" : text)

  // Keep the latest onDone in a ref so the typewriter effect does NOT restart
  // when the parent re-renders with a new callback identity — it only depends
  // on the message text and whether it should stream.
  const onDoneRef = useRef(onDone)
  useEffect(() => {
    onDoneRef.current = onDone
  })

  useEffect(() => {
    if (!shouldStream) {
      setVisibleText(text)
      return
    }

    let index = 0
    let timer: ReturnType<typeof setTimeout> | null = null
    const stepSize = Math.max(2, Math.ceil(text.length / 180))

    function tick() {
      index = Math.min(text.length, index + stepSize)
      setVisibleText(text.slice(0, index))

      if (index < text.length) {
        timer = setTimeout(tick, 18)
      } else {
        onDoneRef.current()
      }
    }

    setVisibleText("")
    timer = setTimeout(tick, 80)

    return () => {
      if (timer) {
        clearTimeout(timer)
      }
    }
  }, [shouldStream, text])

  return (
    <div className="answer-prose text-[0.95rem] text-foreground" dir="auto">
      <FormattedContent text={visibleText} />
      {shouldStream ? <span className="stream-caret" aria-hidden="true" /> : null}
    </div>
  )
}
