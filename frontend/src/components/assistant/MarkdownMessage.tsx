import { Fragment, type ReactNode } from 'react'

interface MarkdownMessageProps {
  content: string
}

function renderInline(text: string): ReactNode[] {
  const nodes: ReactNode[] = []
  const tokenPattern = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g
  let lastIndex = 0
  let match: RegExpExecArray | null

  while ((match = tokenPattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index))
    }

    const token = match[0]
    const key = `${match.index}-${token.length}`
    if (token.startsWith('`') && token.endsWith('`')) {
      nodes.push(
        <code
          key={key}
          className="border border-hairline bg-canvas px-1 py-0.5 font-mono text-[11px] text-accent"
        >
          {token.slice(1, -1)}
        </code>,
      )
    } else if (token.startsWith('**') && token.endsWith('**')) {
      nodes.push(
        <strong key={key} className="font-semibold text-primary">
          {token.slice(2, -2)}
        </strong>,
      )
    } else if (token.startsWith('*') && token.endsWith('*')) {
      nodes.push(
        <em key={key} className="italic text-primary">
          {token.slice(1, -1)}
        </em>,
      )
    }

    lastIndex = tokenPattern.lastIndex
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex))
  }

  return nodes.length > 0 ? nodes : [text]
}

function isTableSeparator(line: string): boolean {
  return /^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$/.test(line)
}

function parseTableCells(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim())
}

function isBlockStart(line: string): boolean {
  const trimmed = line.trim()
  return (
    trimmed.startsWith('```') ||
    /^#{1,3}\s+/.test(trimmed) ||
    trimmed.startsWith('> ') ||
    /^[-*]\s+/.test(trimmed) ||
    /^\d+\.\s+/.test(trimmed) ||
    trimmed.includes('|')
  )
}

export function MarkdownMessage({ content }: MarkdownMessageProps) {
  const lines = content.replace(/\r\n/g, '\n').split('\n')
  const blocks: ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    const trimmed = line.trim()

    if (!trimmed) {
      i += 1
      continue
    }

    // Fenced code block
    if (trimmed.startsWith('```')) {
      const lang = trimmed.slice(3).trim()
      const codeLines: string[] = []
      i += 1
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        codeLines.push(lines[i])
        i += 1
      }
      if (i < lines.length) {
        i += 1
      }
      blocks.push(
        <div
          key={`code-${i}`}
          className="overflow-x-auto border border-hairline bg-canvas"
        >
          {lang && (
            <div className="border-b border-hairline px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-secondary">
              {lang}
            </div>
          )}
          <pre className="p-2.5 font-mono text-[11px] leading-relaxed text-primary">
            <code>{codeLines.join('\n')}</code>
          </pre>
        </div>,
      )
      continue
    }

    // Headings
    const headingMatch = trimmed.match(/^(#{1,3})\s+(.+)$/)
    if (headingMatch) {
      const level = headingMatch[1].length
      const text = headingMatch[2]
      const className =
        level === 1
          ? 'text-sm font-semibold text-primary pt-1'
          : level === 2
            ? 'text-[13px] font-semibold text-primary pt-1'
            : 'text-xs font-semibold uppercase tracking-wider text-accent pt-1'
      blocks.push(
        <p key={`h-${i}`} className={className}>
          {renderInline(text)}
        </p>,
      )
      i += 1
      continue
    }

    // Markdown table
    if (
      trimmed.includes('|') &&
      i + 1 < lines.length &&
      isTableSeparator(lines[i + 1])
    ) {
      const headers = parseTableCells(trimmed)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && lines[i].trim().includes('|')) {
        rows.push(parseTableCells(lines[i]))
        i += 1
      }
      blocks.push(
        <div
          key={`table-${i}`}
          className="overflow-x-auto border border-hairline"
        >
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-hairline bg-canvas">
                {headers.map((header, idx) => (
                  <th
                    key={idx}
                    className="px-2.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-secondary"
                  >
                    {renderInline(header)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-hairline">
              {rows.map((row, rowIdx) => (
                <tr key={rowIdx} className="bg-surface">
                  {headers.map((_, colIdx) => (
                    <td key={colIdx} className="px-2.5 py-1.5 text-primary">
                      {renderInline(row[colIdx] ?? '')}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
      continue
    }

    // Blockquote
    if (trimmed.startsWith('> ')) {
      const quoteLines: string[] = []
      while (i < lines.length && lines[i].trim().startsWith('> ')) {
        quoteLines.push(lines[i].trim().slice(2))
        i += 1
      }
      blocks.push(
        <blockquote
          key={`quote-${i}`}
          className="border-l-2 border-accent/60 bg-canvas/60 px-3 py-1.5 text-xs text-secondary"
        >
          {quoteLines.map((q, idx) => (
            <Fragment key={idx}>
              {idx > 0 && <br />}
              {renderInline(q)}
            </Fragment>
          ))}
        </blockquote>,
      )
      continue
    }

    // Unordered list
    if (/^[-*]\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*]\s+/, ''))
        i += 1
      }
      blocks.push(
        <ul
          key={`ul-${i}`}
          className="list-disc space-y-1 pl-5 text-xs leading-relaxed text-primary"
        >
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item)}</li>
          ))}
        </ul>,
      )
      continue
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ''))
        i += 1
      }
      blocks.push(
        <ol
          key={`ol-${i}`}
          className="list-decimal space-y-1 pl-5 text-xs leading-relaxed text-primary"
        >
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item)}</li>
          ))}
        </ol>,
      )
      continue
    }

    // Paragraph
    const paraLines: string[] = []
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !isBlockStart(lines[i])
    ) {
      paraLines.push(lines[i].trim())
      i += 1
    }
    if (paraLines.length === 0) {
      paraLines.push(trimmed)
      i += 1
    }
    blocks.push(
      <p key={`p-${i}`} className="text-xs leading-relaxed text-primary">
        {paraLines.map((pLine, idx) => (
          <Fragment key={idx}>
            {idx > 0 && ' '}
            {renderInline(pLine)}
          </Fragment>
        ))}
      </p>,
    )
  }

  return <div className="space-y-2">{blocks}</div>
}
