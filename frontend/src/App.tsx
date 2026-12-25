import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AnswerView } from './AnswerView'
import { api, ApiError, type Answer, type Library } from './api'
import { Shelf } from './Shelf'

function Login({ onDone }: { onDone: () => void }) {
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      await api.login(String(new FormData(event.currentTarget).get('password')))
      onDone()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  return (
    <main className="login">
      <h1>Document assistant</h1>
      <form onSubmit={submit}>
        <label>Password<input name="password" type="password" autoComplete="current-password" required autoFocus /></label>
        {error && <p role="alert" className="error">{error}</p>}
        <button className="primary">Sign in</button>
      </form>
    </main>
  )
}

export default function App() {
  const [library, setLibrary] = useState<Library | null>(null)
  const [signedOut, setSignedOut] = useState(false)
  const [excluded, setExcluded] = useState<Set<number>>(new Set())
  const [question, setQuestion] = useState('')
  const [exchanges, setExchanges] = useState<{ id: number; question: string; answer: Answer }[]>([])
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState('')

  const fail = useCallback((e: unknown) => {
    if (e instanceof ApiError && e.status === 401) setSignedOut(true)
    else setError((e as Error).message)
  }, [])

  const refresh = useCallback(async () => {
    try {
      setLibrary(await api.library())
      setSignedOut(false)
      setError('')
    } catch (e) {
      fail(e)
    }
  }, [fail])

  useEffect(() => { void refresh() }, [refresh])

  if (signedOut) return <Login onDone={refresh} />
  if (!library) return error ? <p role="alert" className="error page-error">{error}</p> : null

  const chosen = library.documents.filter((d) => !excluded.has(d.id)).map((d) => d.id)
  const everything = chosen.length === library.documents.length

  async function ask(event: FormEvent) {
    event.preventDefault()
    const text = question.trim()
    setAsking(true)
    setError('')
    try {
      const answer = await api.ask(text, everything ? null : chosen)
      setExchanges((all) => [{ id: all.length, question: text, answer }, ...all])
      setQuestion('')
    } catch (e) {
      fail(e)
    } finally {
      setAsking(false)
    }
  }

  async function signOut() {
    await api.logout().catch(() => {})
    setExchanges([]) // answers can contain private text
    setLibrary(null)
    setSignedOut(true)
  }

  return (
    <div className="shell">
      <header>
        <h1>Document assistant</h1>
        <Shelf library={library} excluded={excluded} onExclude={setExcluded} onChanged={refresh} />
        <div className="foot">
          <p>{library.model ? `Answers are written by ${library.model} on your own Ollama server.` : 'No language model is set up. Answers are sentences from your documents.'}</p>
          <button onClick={signOut}>Sign out</button>
        </div>
      </header>
      <main>
        <form className="ask" onSubmit={ask}>
          <label htmlFor="question">
            {library.documents.length === 0 ? 'Add a document, then ask a question about it' : everything ? 'Ask your documents' : `Ask ${chosen.length} of ${library.documents.length} documents`}
          </label>
          <div>
            <input id="question" value={question} maxLength={1000} disabled={chosen.length === 0} autoComplete="off" onChange={(e) => setQuestion(e.target.value)} />
            <button className="primary" disabled={asking || chosen.length === 0 || !question.trim()}>{asking ? 'Searching…' : 'Ask'}</button>
          </div>
        </form>
        {error && <p role="alert" className="error">{error}</p>}
        <div aria-live="polite">
          {exchanges.map((e) => <AnswerView key={e.id} question={e.question} answer={e.answer} />)}
        </div>
      </main>
    </div>
  )
}
