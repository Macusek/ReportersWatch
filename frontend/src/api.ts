import type { HealthResponse, JobListResponse } from './generated/api'
export type { HealthResponse } from './generated/api'
// Public demo data only. This client does not create an authenticated session.

async function readJson(path: string, signal: AbortSignal): Promise<unknown> {
  const response = await fetch(`/api/${path}`, { signal })
  if (!response.ok) throw new Error('API niedostępne')
  return response.json()
}

export async function getDashboard(signal: AbortSignal): Promise<{ jobs: JobListResponse; health: HealthResponse }> {
  const [jobs, health] = await Promise.all([readJson('jobs', signal), readJson('health', signal)])
  if (!jobs || typeof jobs !== 'object' || !('items' in jobs) || !Array.isArray(jobs.items) || !('total' in jobs) || typeof jobs.total !== 'number' || jobs.items.length !== 0 || jobs.total !== 0) throw new Error('Nieprawidłowy kontrakt demonstracyjny')
  if (!health || typeof health !== 'object' || !('api' in health) || health.api !== 'ok' || !('db' in health) || !['ok', 'unavailable'].includes(String(health.db)) || !('status' in health) || !['ok', 'degraded'].includes(String(health.status))) throw new Error('Nieprawidłowa odpowiedź diagnostyczna')
  return { jobs: jobs as JobListResponse, health: health as HealthResponse }
}
