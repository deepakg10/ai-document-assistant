export interface DocumentInfo {
  id: number
  name: string
  added_at: number
  passages: number
}

export interface Library {
  documents: DocumentInfo[]
  model: string | null
  max_upload_mb: number
}

export interface Source {
  number: number
  document: string
  place: string
  pieces: { text: string; match: boolean }[]
}

export interface Answer {
  kind: 'written' | 'sentences' | 'none'
  text: string
  note: string | null
  sources: Source[]
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

async function request<T>(method: string, path: string, data?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch('/api' + path, {
      method,
      headers: {
        'X-Requested-With': 'app',
        ...(data === undefined || data instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      },
      body: data === undefined || data instanceof FormData ? data : JSON.stringify(data),
    })
  } catch {
    throw new ApiError('Could not reach the server. Check that the backend is running.', 0)
  }
  if (response.status === 204) return undefined as T
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = body?.detail
    // Validation problems arrive as a list. Show the first one.
    const text = Array.isArray(detail) ? String(detail[0]?.msg ?? '').replace('Value error, ', '') : detail
    throw new ApiError(text || `The server returned an error (${response.status}).`, response.status)
  }
  return body as T
}

export const api = {
  login: (password: string) => request<void>('POST', '/login', { password }),
  logout: () => request<void>('POST', '/logout'),
  library: () => request<Library>('GET', '/documents'),
  remove: (id: number) => request<void>('DELETE', `/documents/${id}`),
  ask: (question: string, documentIds: number[] | null) =>
    request<Answer>('POST', '/ask', { question, document_ids: documentIds }),
  upload(file: File) {
    const form = new FormData()
    form.append('file', file)
    return request<DocumentInfo>('POST', '/documents', form)
  },
}
