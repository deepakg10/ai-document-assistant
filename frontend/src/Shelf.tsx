import { useRef, useState, type DragEvent } from 'react'
import { api, type DocumentInfo, type Library } from './api'

interface Props {
  library: Library
  excluded: Set<number>
  onExclude: (excluded: Set<number>) => void
  onChanged: () => Promise<void>
}

/** The list of documents. The ticked ones are searched. */
export function Shelf({ library, excluded, onExclude, onChanged }: Props) {
  const picker = useRef<HTMLInputElement>(null)
  const [status, setStatus] = useState('')
  const [errors, setErrors] = useState<string[]>([])
  const [dragging, setDragging] = useState(false)
  const [confirming, setConfirming] = useState<number | null>(null)

  async function upload(files: File[]) {
    const problems: string[] = []
    setErrors([])
    for (const file of files) {
      setStatus(`Reading ${file.name}…`)
      if (file.size > library.max_upload_mb * 1024 * 1024) {
        problems.push(`${file.name}: larger than ${library.max_upload_mb} MB.`)
        continue
      }
      try {
        await api.upload(file)
      } catch (e) {
        problems.push(`${file.name}: ${(e as Error).message}`)
      }
    }
    setStatus('')
    setErrors(problems)
    await onChanged()
  }

  function toggle(id: number) {
    const next = new Set(excluded)
    if (!next.delete(id)) next.add(id)
    onExclude(next)
  }

  async function remove(document: DocumentInfo) {
    setConfirming(null)
    try {
      await api.remove(document.id)
    } catch (e) {
      setErrors([(e as Error).message])
    }
    await onChanged()
  }

  function drop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    if (!status) void upload([...event.dataTransfer.files])
  }

  return (
    <section
      className={dragging ? 'shelf dragging' : 'shelf'}
      aria-label="Documents"
      onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
      onDragLeave={() => setDragging(false)}
      onDrop={drop}
    >
      <h2>Documents</h2>
      <ul>
        {library.documents.map((d) => (
          <li key={d.id}>
            <label title={d.name}>
              <input type="checkbox" checked={!excluded.has(d.id)} onChange={() => toggle(d.id)} />
              <span>{d.name}</span>
            </label>
            {confirming === d.id ? (
              <span className="confirm">
                <button onClick={() => remove(d)}>Delete</button>
                <button onClick={() => setConfirming(null)}>Keep</button>
              </span>
            ) : (
              <button aria-label={`Delete ${d.name}`} onClick={() => setConfirming(d.id)}>
                <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 4 8 8m0-8-8 8" /></svg>
              </button>
            )}
          </li>
        ))}
      </ul>
      <button className="add" disabled={status !== ''} onClick={() => picker.current?.click()}>{status || 'Add documents'}</button>
      <input
        ref={picker}
        type="file"
        hidden
        multiple
        aria-label="Files"
        accept=".pdf,.docx,.txt"
        onChange={(e) => {
          const files = [...(e.target.files ?? [])]
          e.target.value = ''
          void upload(files)
        }}
      />
      <p className="hint">PDF, DOCX or TXT, up to {library.max_upload_mb} MB. You can also drop files here.</p>
      {errors.length > 0 && <div role="alert" className="error">{errors.map((e) => <p key={e}>{e}</p>)}</div>}
    </section>
  )
}
