import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { splitCitations } from './AnswerView'
import App from './App'
import type { Answer, Library } from './api'

const library: Library = {
  documents: [
    { id: 1, name: 'handbook.pdf', added_at: 1, passages: 4 },
    { id: 2, name: 'prices.docx', added_at: 2, passages: 1 },
  ],
  model: null,
  max_upload_mb: 1,
}
const answer: Answer = {
  kind: 'sentences',
  text: 'You get 24 days. [1] They expire in March. [2] <img src=x>',
  note: null,
  sources: [
    { number: 1, document: 'handbook.pdf', place: 'Page 3', pieces: [{ text: 'You get 24 ', match: false }, { text: 'days', match: true }] },
    { number: 2, document: 'prices.docx', place: 'Section “Leave”', pieces: [{ text: 'Until March', match: false }] },
  ],
}

let answers: Record<string, { status?: number; body?: unknown }>
const fetchMock = vi.fn()
const sent = (method: string, path: string) =>
  fetchMock.mock.calls.filter(([url, init]) => init.method === method && url === '/api' + path)

beforeEach(() => {
  answers = { 'GET /documents': { body: library }, 'POST /ask': { body: answer }, 'POST /documents': { status: 201, body: {} } }
  fetchMock.mockReset()
  fetchMock.mockImplementation((path: string, init: RequestInit) => {
    const { status = 200, body } = answers[`${init.method} ${path.replace('/api', '')}`] ?? { status: 204 }
    return Promise.resolve(new Response(body === undefined ? null : JSON.stringify(body), { status }))
  })
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(cleanup)

const click = (name: string) => userEvent.click(screen.getByRole('button', { name }))

async function ask() {
  render(<App />)
  await userEvent.type(await screen.findByRole('textbox'), 'How much leave?')
  await click('Ask')
}

test('signs in and out', async () => {
  answers['GET /documents'] = { status: 401, body: { detail: 'Sign in to continue.' } }
  answers['POST /login'] = { status: 401, body: { detail: 'The password is not correct.' } }
  render(<App />)
  await userEvent.type(await screen.findByLabelText('Password'), 'some-password')
  await click('Sign in')
  expect((await screen.findByRole('alert')).textContent).toBe('The password is not correct.')
  delete answers['POST /login']
  answers['GET /documents'] = { body: library }
  await click('Sign in')
  expect(await screen.findByText('handbook.pdf')).toBeTruthy()
  await click('Sign out')
  expect(await screen.findByLabelText('Password')).toBeTruthy()
})

test('answers with sources that open from the citations', async () => {
  await ask()
  expect(await screen.findByRole('heading', { name: 'How much leave?' })).toBeTruthy()
  expect(JSON.parse(sent('POST', '/ask')[0]![1].body)).toEqual({ question: 'How much leave?', document_ids: null })
  expect(screen.getByText('days', { selector: 'mark' })).toBeTruthy()
  await click('Show source 2')
  expect(screen.getByText('Until March')).toBeTruthy()
  expect(screen.queryByText('days', { selector: 'mark' })).toBeNull()
  await userEvent.click(screen.getByRole('button', { expanded: true }))
  expect(screen.queryByText('Until March')).toBeNull()
})

test('shows answers as text, never as HTML', async () => {
  await ask()
  expect(await screen.findByText(/<img src=x>/)).toBeTruthy()
  expect(document.querySelector('img')).toBeNull()
})

test('explains written answers, warnings and missing answers', async () => {
  answers['POST /ask'] = { body: { ...answer, kind: 'written', note: 'This answer names no source.' } }
  await ask()
  expect(await screen.findByText(/Written by a language model/)).toBeTruthy()
  expect(screen.getByText('This answer names no source.')).toBeTruthy()
  answers['POST /ask'] = { body: { kind: 'none', text: 'Not in your documents.', note: null, sources: [] } }
  await userEvent.type(screen.getByRole('textbox'), 'Other?')
  await click('Ask')
  expect(await screen.findByText('Not in your documents.')).toBeTruthy()
})

test('asks only the ticked documents', async () => {
  render(<App />)
  await userEvent.click(await screen.findByLabelText('handbook.pdf'))
  expect(screen.getByText('Ask 1 of 2 documents')).toBeTruthy()
  await userEvent.type(screen.getByRole('textbox'), 'Price?')
  await click('Ask')
  await waitFor(() => expect(sent('POST', '/ask')).toHaveLength(1))
  expect(JSON.parse(sent('POST', '/ask')[0]![1].body).document_ids).toEqual([2])
  await userEvent.click(screen.getByLabelText('handbook.pdf'))
  expect(screen.getByText('Ask your documents')).toBeTruthy()
})

test('uploads files and reports each problem', async () => {
  answers['POST /documents'] = { status: 422, body: { detail: 'No text was found.' } }
  render(<App />)
  await screen.findByText('handbook.pdf')
  await userEvent.upload(screen.getByLabelText('Files'), [
    new File(['x'], 'scan.pdf'),
    new File(['a'.repeat(1024 * 1024 + 1)], 'big.txt'),
  ])
  const alert = within(await screen.findByRole('alert'))
  expect(alert.getByText('scan.pdf: No text was found.')).toBeTruthy()
  expect(alert.getByText('big.txt: larger than 1 MB.')).toBeTruthy()
  expect(sent('POST', '/documents')).toHaveLength(1)
  expect(sent('POST', '/documents')[0]![1].headers['Content-Type']).toBeUndefined()
})

test('accepts dropped files', async () => {
  render(<App />)
  const shelf = await screen.findByRole('region', { name: 'Documents' })
  fireEvent.dragOver(shelf)
  expect(shelf.className).toContain('dragging')
  fireEvent.dragLeave(shelf)
  fireEvent.drop(shelf, { dataTransfer: { files: [new File(['x'], 'a.txt')] } })
  await waitFor(() => expect(sent('POST', '/documents')).toHaveLength(1))
  await screen.findByRole('button', { name: 'Add documents' })
})

test('deletes only after confirmation', async () => {
  render(<App />)
  await screen.findByText('handbook.pdf')
  await click('Delete handbook.pdf')
  await click('Keep')
  expect(sent('DELETE', '/documents/1')).toHaveLength(0)
  await click('Delete handbook.pdf')
  answers['DELETE /documents/1'] = { status: 404, body: { detail: 'This document no longer exists.' } }
  await click('Delete')
  expect((await screen.findByRole('alert')).textContent).toContain('no longer exists')
})

test('an empty library asks for a document first', async () => {
  answers['GET /documents'] = { body: { ...library, documents: [], model: 'llama3.2' } }
  render(<App />)
  expect(await screen.findByText(/Add a document, then ask/)).toBeTruthy()
  expect((screen.getByRole('textbox') as HTMLInputElement).disabled).toBe(true)
  expect(screen.getByText(/written by llama3.2/)).toBeTruthy()
})

test('an expired session leads back to the login', async () => {
  answers['POST /ask'] = { status: 401, body: { detail: 'Sign in to continue.' } }
  await ask()
  expect(await screen.findByLabelText('Password')).toBeTruthy()
})

test('reports a server that cannot be reached', async () => {
  fetchMock.mockRejectedValue(new TypeError())
  render(<App />)
  expect((await screen.findByRole('alert')).textContent).toContain('Could not reach the server')
})

test('citations to unknown sources stay plain text', () => {
  expect(splitCitations('a [1] b [7]', [1])).toEqual(['a ', 1, ' b ', '[7]'])
})
