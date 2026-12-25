import { useState } from 'react'
import type { Answer } from './api'

/** Turns the [1] marks in an answer into buttons. Everything else stays plain text. */
export function splitCitations(text: string, known: number[]): (string | number)[] {
  return text
    .split(/(\[\d{1,3}\])/)
    .filter(Boolean)
    .map((part) => {
      const number = /^\[(\d+)\]$/.exec(part)
      return number && known.includes(Number(number[1])) ? Number(number[1]) : part
    })
}

export function AnswerView({ question, answer }: { question: string; answer: Answer }) {
  const [active, setActive] = useState(answer.sources[0]?.number ?? null)
  const known = answer.sources.map((s) => s.number)

  return (
    <article className="exchange">
      <h2>{question}</h2>
      <div className="answer">
        <p className={answer.kind === 'none' ? 'prose nothing' : 'prose'}>
          {splitCitations(answer.text, known).map((part, i) =>
            typeof part === 'number' ? (
              <button key={i} className="cite" aria-label={`Show source ${part}`} aria-pressed={active === part} onClick={() => setActive(part)}>{part}</button>
            ) : (
              part
            ),
          )}
        </p>
        {answer.note && <p className="note">{answer.note}</p>}
        {answer.kind === 'sentences' && !answer.note && <p className="note">Sentences taken directly from your documents.</p>}
        {answer.kind === 'written' && <p className="note">Written by a language model. Check important details in the source.</p>}
      </div>
      {answer.sources.length > 0 && (
        <aside aria-label="Sources">
          {answer.sources.map((s) => (
            <section key={s.number} className={active === s.number ? 'source open' : 'source'}>
              <button className="source-head" aria-expanded={active === s.number} onClick={() => setActive(active === s.number ? null : s.number)}>
                <span className="number">{s.number}</span>
                <span>{s.document}<small>{s.place}</small></span>
              </button>
              {active === s.number && (
                <blockquote>{s.pieces.map((p, i) => (p.match ? <mark key={i}>{p.text}</mark> : p.text))}</blockquote>
              )}
            </section>
          ))}
        </aside>
      )}
    </article>
  )
}
