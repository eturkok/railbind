import assert from 'node:assert/strict'
import test from 'node:test'
import { request } from '../src/transport.ts'

test('the service console only sends JSON to its same-origin gateway', async t => {
  const body = { target: 'staff-chat', text: 'Demo' }
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/test')
    assert.equal(options.redirect, 'error')
    assert.equal(options.method, 'POST')
    assert.deepEqual(options.headers, { 'Content-Type': 'application/json' })
    assert.deepEqual(JSON.parse(options.body), body)
    return Response.json([{ answer: 'ok' }])
  })
  assert.deepEqual(await request('test', body), [{ answer: 'ok' }])
})

test('gateway rejections do not trigger login, retries or direct service calls', async t => {
  const replies = [
    new Response('', { status: 401 }),
    new Response('Denied', { status: 403 }),
    Response.json({ error: { code: 'ORIGIN_DENIED' } }, { status: 403 }),
    Response.json({ error: { code: 'STALE_REVISION' } }, { status: 409 }),
  ]
  const transport = t.mock.method(globalThis, 'fetch', async () => replies.shift())
  await assert.rejects(request('state'), /GATEWAY_REJECTED/)
  await assert.rejects(request('action', {}), /GATEWAY_REJECTED/)
  await assert.rejects(request('action', {}), /ORIGIN_DENIED/)
  await assert.rejects(request('action', {}), /STALE_REVISION/)
  assert.equal(transport.mock.callCount(), 4)
})
