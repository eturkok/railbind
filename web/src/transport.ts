export async function request<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const deadline = AbortSignal.timeout(body === undefined ? 20000 : 125000)
  const response = await fetch('/api/' + path, {
    method: body === undefined ? 'GET' : 'POST',
    cache: 'no-store',
    redirect: 'error',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
  })
  if (response.status === 401) throw Error('GATEWAY_REJECTED')
  const data = await response.json().catch(() => null)
  if (response.status === 403 && data?.error?.code !== 'ORIGIN_DENIED') throw Error('GATEWAY_REJECTED')
  if (data == null) throw Error('SERVER_ERROR')
  if (!response.ok) throw Error(data.error?.code ?? 'SERVER_ERROR')
  return data
}
