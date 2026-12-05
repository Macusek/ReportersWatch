import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

afterEach(() => vi.unstubAllGlobals())
const healthy = (path: string) => Promise.resolve({ ok: true, json: () => Promise.resolve(path.endsWith('jobs') ? { items: [], total: 0 } : { status: 'ok', api: 'ok', db: 'ok' }) })

describe('demo shell', () => {
  it('does not collect credentials or pretend to authenticate', () => {
    render(<App />)
    expect(screen.getByText(/Demo nie tworzy sesji/)).toBeInTheDocument()
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/hasło/i)).not.toBeInTheDocument()
  })
  it('fetches the empty dashboard and moves keyboard focus to its heading', async () => {
    vi.stubGlobal('fetch', vi.fn(healthy))
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: /Otwórz dashboard demo/ }))
    expect(await screen.findByText('Tu pojawią się Twoje materiały')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1 })).toHaveFocus()
    expect(screen.getByText('API: ok · DB: ok')).toBeInTheDocument()
  })
  it('shows loading while API is pending', async () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: /Otwórz dashboard demo/ }))
    expect(screen.getByRole('status')).toHaveTextContent('Wczytywanie zadań')
  })
  it('shows API errors and allows retry', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new Error('offline'))
    vi.stubGlobal('fetch', fetchMock)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: /Otwórz dashboard demo/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Nie udało się pobrać danych')
    fetchMock.mockImplementation(healthy)
    await userEvent.click(screen.getByRole('button', { name: 'Spróbuj ponownie' }))
    expect(await screen.findByText('Tu pojawią się Twoje materiały')).toBeInTheDocument()
  })
  it('reports unavailable database without disguising it as healthy', async () => {
    vi.stubGlobal('fetch', vi.fn((path: string) => Promise.resolve({ ok: true, json: () => Promise.resolve(path.endsWith('jobs') ? { items: [], total: 0 } : { status: 'degraded', api: 'ok', db: 'unavailable' }) })))
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: /Otwórz dashboard demo/ }))
    expect(await screen.findByText('Baza niedostępna')).toBeInTheDocument()
  })
  it('rejects unexpected jobs data rather than exposing media in public demo', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve({ items: [{ id: 'unexpected' }], total: 1 }) })))
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: /Otwórz dashboard demo/ }))
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument())
  })
})
