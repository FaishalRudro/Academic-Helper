import { memo, type ReactNode } from "react"
import katex from "katex"
import "katex/dist/katex.min.css"

// ---------------------------------------------------------------------------
// HTML entity decoder
// ---------------------------------------------------------------------------

function decodeEntities(str: string): string {
  return str
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&nbsp;/g, " ")
    .replace(/&times;/g, "×")
    .replace(/&divide;/g, "÷")
    .replace(/&minus;/g, "−")
    .replace(/&plus;/g, "+")
    .replace(/&le;/g, "≤")
    .replace(/&ge;/g, "≥")
    .replace(/&ne;/g, "≠")
    .replace(/&infin;/g, "∞")
    .replace(/&alpha;/g, "α")
    .replace(/&beta;/g, "β")
    .replace(/&theta;/g, "θ")
    .replace(/&pi;/g, "π")
    .replace(/&radic;/g, "√")
}

// ---------------------------------------------------------------------------
// LaTeX / KaTeX renderer
// NOTE: Do NOT redefine built-in KaTeX symbols (\therefore, \because, etc.)
//       Redefining them causes recursive macro errors and red error output.
// ---------------------------------------------------------------------------

function renderLatex(src: string, displayMode: boolean, key: string): ReactNode {
  const input = decodeEntities(src.trim())
  try {
    const html = katex.renderToString(input, {
      displayMode,
      throwOnError: false,
      // "html" only (not "htmlAndMathml"): the hidden MathML copy is otherwise
      // selectable, so copying a rendered equation duplicated the text
      // (visual + MathML). HTML-only renders identically and copies once.
      output: "html",
      trust: false,
      strict: false,
      // Only add macros for things NOT natively in KaTeX 0.16
      macros: {
        "\\implies": "\\Rightarrow",
        "\\iff": "\\Leftrightarrow",
      },
    })
    if (displayMode) {
      return (
        <div
          key={key}
          className="latex-display-block"
          dangerouslySetInnerHTML={{ __html: html }}
        />
      )
    }
    return (
      <span
        key={key}
        className="latex-inline"
        dangerouslySetInnerHTML={{ __html: html }}
      />
    )
  } catch {
    // Graceful fallback — never crash, show something readable
    if (displayMode) {
      return (
        <div key={key} className="latex-fallback">
          {input}
        </div>
      )
    }
    return <span key={key} className="latex-fallback">{input}</span>
  }
}

// ---------------------------------------------------------------------------
// Step 1: Top-level split — pull out $$...$$, \[...\], \(...\) FIRST.
// This must happen before any line-by-line processing so that multi-line
// display math blocks are never broken apart.
// ---------------------------------------------------------------------------

type Segment =
  | { kind: "display-math"; src: string }
  | { kind: "inline-math"; src: string }
  | { kind: "text-block"; value: string }

function splitDisplayMath(text: string): Segment[] {
  const segments: Segment[] = []
  const re = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)/g
  let last = 0
  let m: RegExpExecArray | null
  // eslint-disable-next-line no-cond-assign
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) {
      segments.push({ kind: "text-block", value: text.slice(last, m.index) })
    }
    if (m[3] !== undefined) {
      // \(...\) — always inline
      segments.push({ kind: "inline-math", src: m[3] })
    } else {
      const src = (m[1] ?? m[2]) as string
      // Safety net: if the extracted block still contains $ signs, it means
      // the backend wrapped mixed prose+inline-math in $$..$$.
      // Downgrade to text-block so the inline tokeniser handles it correctly.
      if (src.includes("$")) {
        segments.push({ kind: "text-block", value: src })
      } else {
        segments.push({ kind: "display-math", src })
      }
    }
    last = m.index + m[0].length
  }
  if (last < text.length) segments.push({ kind: "text-block", value: text.slice(last) })
  return segments
}

// ---------------------------------------------------------------------------
// Step 2: Inline $...$ tokeniser for a single text line.
// Only called AFTER display-math has already been stripped out.
// ---------------------------------------------------------------------------

type InlineToken =
  | { type: "text"; value: string }
  | { type: "latex-inline"; src: string }

function tokeniseInlineMath(text: string): InlineToken[] {
  const tokens: InlineToken[] = []
  // (?<!\$)\$ — don't match the $ inside $$
  // ([^$\n]+?) — content: no newlines, no $
  // \$(?!\$) — closing $, not part of $$
  const re = /(?<!\$)\$([^$\n]+?)\$(?!\$)/g
  let last = 0
  let m: RegExpExecArray | null
  // eslint-disable-next-line no-cond-assign
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) tokens.push({ type: "text", value: text.slice(last, m.index) })
    tokens.push({ type: "latex-inline", src: m[1] })
    last = m.index + m[0].length
  }
  if (last < text.length) tokens.push({ type: "text", value: text.slice(last) })
  return tokens
}

// ---------------------------------------------------------------------------
// Inline markdown rules (applied to plain-text tokens only)
// ---------------------------------------------------------------------------

type InlineFormatRule = {
  regex: RegExp
  render: (match: RegExpMatchArray, key: string) => ReactNode
}

const inlineFormatRules: InlineFormatRule[] = [
  // Code span — highest priority
  {
    regex: /`([^`]+)`/,
    render: (m, k) => <code key={k}>{m[1]}</code>,
  },
  // Bold + italic ***...***
  {
    regex: /\*\*\*([^*]+)\*\*\*/,
    render: (m, k) => <strong key={k}><em>{renderInlineText(m[1], k)}</em></strong>,
  },
  // Bold **...**
  {
    regex: /\*\*(.+?)\*\*/,
    render: (m, k) => <strong key={k}>{renderInlineText(m[1], k)}</strong>,
  },
  // Bold __...__
  {
    regex: /__(.+?)__/,
    render: (m, k) => <strong key={k}>{renderInlineText(m[1], k)}</strong>,
  },
  // Italic *...*
  {
    regex: /(?<!\*)\*([^*\n]+?)\*(?!\*)/,
    render: (m, k) => <em key={k}>{renderInlineText(m[1], k)}</em>,
  },
  // Italic _..._  (CommonMark: underscores are NOT emphasis intra-word, so a
  // "_" touching a letter/digit/backslash — e.g. inside LaTeX like \log_a — is
  // left alone. This prevents mangling math subscripts written without $...$.)
  {
    regex: /(?<![\w\\])_([^_\n]+?)_(?![\w])/,
    render: (m, k) => <em key={k}>{renderInlineText(m[1], k)}</em>,
  },
  // Strikethrough ~~...~~
  {
    regex: /~~([^~]+)~~/,
    render: (m, k) => <del key={k}>{renderInlineText(m[1], k)}</del>,
  },
  // Hyperlink
  {
    regex: /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/,
    render: (m, k) => (
      <a href={m[2]} key={k} rel="noreferrer" target="_blank">
        {renderInlineText(m[1], k)}
      </a>
    ),
  },
]

export function renderInlineText(text: string, keyPrefix = "i"): ReactNode[] {
  if (!text) return []
  const tokens = tokeniseInlineMath(text)
  const nodes: ReactNode[] = []

  tokens.forEach((token, ti) => {
    const tKey = `${keyPrefix}-t${ti}`
    if (token.type === "latex-inline") {
      nodes.push(renderLatex(token.src, false, tKey))
      return
    }

    // Apply markdown rules to plain-text segments
    let remaining = token.value
    let passKey = tKey
    while (remaining.length > 0) {
      let earliest: { rule: InlineFormatRule; match: RegExpMatchArray } | null = null
      for (const rule of inlineFormatRules) {
        const rx = new RegExp(rule.regex.source, rule.regex.flags.replace("g", ""))
        const match = remaining.match(rx)
        if (match && (match.index ?? -1) >= 0) {
          if (!earliest || (match.index ?? 0) < (earliest.match.index ?? Number.MAX_SAFE_INTEGER)) {
            earliest = { rule, match }
          }
        }
      }
      if (!earliest || earliest.match.index === undefined) {
        nodes.push(remaining)
        break
      }
      const { rule, match } = earliest
      const idx = match.index ?? 0
      if (idx > 0) nodes.push(remaining.slice(0, idx))
      const nodeKey = `${passKey}-${idx}-${match[0].length}`
      nodes.push(rule.render(match, nodeKey))
      remaining = remaining.slice(idx + match[0].length)
      passKey = `${nodeKey}-r`
    }
  })

  return nodes
}

// ---------------------------------------------------------------------------
// Line-level helpers
// ---------------------------------------------------------------------------

/**
 * A line is "pure LaTeX" (no $ delimiters, raw LaTeX source) when:
 *  - It has NO $ signs (lines with $ should go through inline tokeniser)
 *  - AND (starts with \ command OR starts with a math operator)
 *  - AND has no Bengali/Arabic/Devanagari text (those are prose)
 *
 * KEY RULE: If the line contains $ signs, it is NOT a raw-LaTeX line —
 * it should be rendered through renderInlineText() to handle the $...$
 * inline math tokens embedded in Bengali/English prose.
 */
function isPureLatexLine(line: string): boolean {
  const t = line.trim()
  if (!t) return false
  // Lines that contain $ must NOT be treated as pure LaTeX —
  // they have their own inline $..$ math tokens to be parsed.
  if (t.includes("$")) return false
  // Lines with Bengali LETTERS are prose. Bengali DIGITS (U+09E6\u2013U+09EF) are
  // NOT prose \u2014 the source textbooks write math with Bengali numerals, so a line
  // like "x^\u09EA = \u09E9 \times \u09E9" is genuine math and must still render.
  if (/[\u0980-\u09E5\u09F0-\u09FF]/.test(t)) return false
  // Must start with: backslash command OR math operator symbol
  if (/^\\[a-zA-Z]/.test(t)) return true
  // These symbols never legitimately start an English sentence or bullet, so
  // seeing one alone is enough evidence.
  if (/^[=⇒∴∵→←⟺×÷≤≥≠∞]/.test(t)) return true
  // "-", "+", "&" ARE ambiguous — English bullet lists routinely start with
  // "- " or "+ ", and "&" can mean "and". Only trust them as math if the rest
  // of the line doesn't read as prose (no two ordinary words in a row, e.g.
  // "- read and understand texts" must NOT become a raw-LaTeX line).
  // The gap between the two words can be punctuation too, not just a space —
  // e.g. "- Section: Introduction" (a reference-list label) has a colon
  // right after "Section", so a whitespace-only gap check would miss it and
  // wrongly send it through KaTeX as math.
  if (/^[+\-&]/.test(t)) {
    const rest = t.slice(1).trim()
    const looksLikeProse = /[a-zA-Z]{3,}[^a-zA-Z0-9]{1,3}[a-zA-Z]{2,}/.test(rest)
    if (!looksLikeProse) return true
  }
  // A line that is purely made of numbers (EN or BN), operators, and LaTeX
  // commands, e.g. "= a^2 + 2ab + b^2" or "x^৪ = ৩ \times ৩" without $ signs
  if (/^[\d\s\w=+\-×÷^_{}()\[\]\\.,!০-৯]+$/.test(t) && /\\[a-zA-Z]/.test(t)) return true
  return false
}

function hasBeginEnd(line: string): boolean {
  return /\\begin\{|\\end\{/.test(line)
}

/**
 * A line that is ENTIRELY wrapped in a single $...$ pair should be
 * rendered as a display math block (not inline).
 * e.g. "$(a+b)^2 = (a+b)(a+b)$"
 */
function extractFullLineMath(line: string): string | null {
  const t = line.trim()
  // Must start with $ and end with $, with nothing before/after
  const m = t.match(/^\$([^$\n]+)\$$/)
  if (!m) return null
  // Must look like math (has operators/superscripts/LaTeX)
  if (/[=^_\\+\-×÷∴{}()\[\]]/.test(m[1])) return m[1]
  return null
}

/**
 * Detect lines with an ODD number of $ (broken/missing delimiter).
 * Strip the lone $ and render as display math if the content looks math-like.
 */
function fixBrokenDollarLine(line: string): string | null {
  const t = line.trim()
  const count = (t.match(/\$/g) || []).length
  if (count === 0 || count % 2 === 0) return null
  // Must look like math content
  if (!/[\\^_=+\-×÷∴⇒{}\[\]()]/.test(t)) return null
  // Bengali prose with stray $ — do not strip
  if (/[\u0980-\u09E5\u09F0-\u09FF]/.test(t)) return null
  const cleaned = t.replace(/\$/g, "").trim()
  return cleaned || null
}

// ---------------------------------------------------------------------------
// Markdown table helpers
// ---------------------------------------------------------------------------

function isTableRow(line: string) { return /^\s*\|.+\|/.test(line) }
function isTableSep(line: string) { return /^\s*\|[\s|:\-]+\|/.test(line) && /[-]{2,}/.test(line) }
function parseRow(line: string): string[] {
  return line.replace(/^\s*\|/, "").replace(/\|\s*$/, "").split("|").map((c) => c.trim())
}

interface TableBlock { kind: "table"; headers: string[]; rows: string[][] }
interface LineBlock  { kind: "lines"; lines: string[] }
type Chunk = TableBlock | LineBlock

function toChunks(lines: string[]): Chunk[] {
  const chunks: Chunk[] = []
  let i = 0
  while (i < lines.length) {
    if (isTableRow(lines[i]) && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const headers = parseRow(lines[i])
      i += 2
      const rows: string[][] = []
      while (i < lines.length && isTableRow(lines[i])) { rows.push(parseRow(lines[i])); i++ }
      chunks.push({ kind: "table", headers, rows })
    } else {
      const last = chunks.at(-1)
      if (last?.kind === "lines") last.lines.push(lines[i])
      else chunks.push({ kind: "lines", lines: [lines[i]] })
      i++
    }
  }
  return chunks
}

function renderTable(table: TableBlock, key: string): ReactNode {
  return (
    <div key={key} className="formatted-table-wrapper">
      <table className="formatted-table">
        <thead>
          <tr>{table.headers.map((h, i) => <th key={i}>{renderInlineText(h, `${key}-h${i}`)}</th>)}</tr>
        </thead>
        <tbody>
          {table.rows.map((row, ri) => (
            <tr key={ri}>
              {row.map((cell, ci) => <td key={ci}>{renderInlineText(cell, `${key}-c${ri}-${ci}`)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Single line renderer — called only for lines that are NOT pure-LaTeX
// ---------------------------------------------------------------------------

function renderLine(line: string, key: string): ReactNode {
  // Odd-dollar broken line → display math (only if NO Bengali text)
  const repaired = fixBrokenDollarLine(line)
  if (repaired) return renderLatex(repaired, true, key)

  // Full-line single $...$ → display math
  const fullMath = extractFullLineMath(line)
  if (fullMath) return renderLatex(fullMath, true, key)

  // \begin{...} environments
  if (hasBeginEnd(line)) return renderLatex(line.trim(), true, key)

  // Empty line → spacer
  if (!line.trim()) return <div className="formatted-space" key={key} />

  // Heading
  const hm = line.match(/^(#{1,6})\s+(.+)$/)
  if (hm) {
    const content = renderInlineText(hm[2], key)
    const d = hm[1].length
    if (d === 1) return <h3 className="formatted-heading text-lg" key={key}>{content}</h3>
    if (d <= 3) return <h4 className="formatted-heading text-base" key={key}>{content}</h4>
    return <h5 className="formatted-heading text-sm" key={key}>{content}</h5>
  }

  // Horizontal rule
  if (/^[-*_]{3,}\s*$/.test(line.trim())) return <hr key={key} className="formatted-hr" />

  // Blockquote
  if (/^\s*>\s?/.test(line)) {
    const inner = line.replace(/^\s*>\s?/, "")
    return <blockquote key={key} className="formatted-blockquote">{renderInlineText(inner, key)}</blockquote>
  }

  // Unordered list
  const bullet = line.match(/^\s*[-*•]\s+(.+)$/)
  if (bullet) {
    return (
      <p className="formatted-list-item" key={key}>
        <span>•</span>
        <span>{renderInlineText(bullet[1], key)}</span>
      </p>
    )
  }

  // Ordered list
  const ordered = line.match(/^\s*(\d+)[.)]\s+(.+)$/)
  if (ordered) {
    return (
      <p className="formatted-list-item" key={key}>
        <span>{ordered[1]}.</span>
        <span>{renderInlineText(ordered[2], key)}</span>
      </p>
    )
  }

  // Default: paragraph with inline math/markdown rendering
  return <p key={key}>{renderInlineText(line, key)}</p>
}

// ---------------------------------------------------------------------------
// Text-block renderer — groups consecutive pure-LaTeX lines together so
// multi-step proofs render as one aligned display block.
// ---------------------------------------------------------------------------

function renderTextBlock(blockText: string, blockIndex: number): ReactNode[] {
  const lines = blockText.split(/\r?\n/)
  const chunks = toChunks(lines)
  const nodes: ReactNode[] = []

  chunks.forEach((chunk, ci) => {
    const ck = `b${blockIndex}-c${ci}`
    if (chunk.kind === "table") {
      nodes.push(renderTable(chunk, ck))
      return
    }

    let latexGroup: string[] = []

    function flush() {
      if (!latexGroup.length) return
      // Join consecutive pure-LaTeX lines into one display block
      const src = latexGroup.map((l) => l.trim()).join("\n")
      nodes.push(renderLatex(src, true, `${ck}-ltx-${nodes.length}`))
      latexGroup = []
    }

    chunk.lines.forEach((line, li) => {
      // Check pure-LaTeX first (no $ signs, no Bengali)
      const repaired   = fixBrokenDollarLine(line)
      const fullMath   = extractFullLineMath(line)
      const hasBegin   = hasBeginEnd(line)
      const pureLaTeX  = isPureLatexLine(line)

      if (repaired) {
        latexGroup.push(repaired)
      } else if (fullMath) {
        latexGroup.push(fullMath)
      } else if (hasBegin) {
        latexGroup.push(line.trim())
      } else if (pureLaTeX) {
        latexGroup.push(line.trim())
      } else {
        // Not pure LaTeX — flush the group, then render as prose/inline-math
        flush()
        nodes.push(renderLine(line, `${ck}-l${li}`))
      }
    })

    flush()
  })

  return nodes
}

// ---------------------------------------------------------------------------
// Public entry point
// ---------------------------------------------------------------------------

/**
 * Memoized wrapper around renderFormattedAnswer. Because the rendered output
 * contains KaTeX `dangerouslySetInnerHTML` nodes, re-running it on every parent
 * re-render (e.g. selecting an MCQ option) recreates that HTML — which on some
 * GPUs makes Chrome fail to repaint the surrounding scroll container (blank
 * screen). Keyed only on `text`, this skips re-rendering when the content is
 * unchanged, keeping the KaTeX DOM stable across selection/state changes.
 */
export const FormattedContent = memo(function FormattedContent({ text }: { text: string }) {
  return <>{renderFormattedAnswer(text)}</>
})

// PDF->Markdown conversion leaves image references like "![img-3.jpeg](img-3.jpeg)"
// pointing at files that were never extracted/uploaded — there's no real image
// to show, so displaying the raw markdown syntax is pure noise. Strip every
// image reference before any other processing; a lone leftover blank line
// from a removed reference is harmless (the formatter already treats blank
// lines as spacers).
const IMAGE_MARKDOWN_RE = /!\[[^\]\n]*\]\([^)\n]*\)/g

export function renderFormattedAnswer(text: string): ReactNode[] {
  if (!text) return []
  const decoded = decodeEntities(text).replace(IMAGE_MARKDOWN_RE, "")
  const segments = splitDisplayMath(decoded)
  const nodes: ReactNode[] = []
  segments.forEach((seg, si) => {
    if (seg.kind === "display-math") {
      nodes.push(renderLatex(seg.src, true, `dm-${si}`))
    } else if (seg.kind === "inline-math") {
      nodes.push(renderLatex(seg.src, false, `im-${si}`))
    } else {
      nodes.push(...renderTextBlock(seg.value, si))
    }
  })
  return nodes
}

// ---------------------------------------------------------------------------
// Misc utilities
// ---------------------------------------------------------------------------

export function createId(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

export function formatDate(value: string) {
  if (!value) return ""
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat("bn-BD", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date)
}

export function percent(value: number) {
  return `${Math.round(value * 100)}%`
}
