import { describe, expect, it, vi } from 'vitest'
import { createApiClient } from '../api'
import { ApiClientError } from '../types'
import type { HostContext } from '../types'

const hostContext: HostContext = { session_ref: 's', user_ref: 'u', page_url: 'https://host.example/page' }

function jsonResponse(body: unknown, init: { ok: boolean; status?: number; statusText?: string }) {
  return {
    ok: init.ok,
    status: init.status ?? (init.ok ? 200 : 500),
    statusText: init.statusText ?? '',
    json: async () => body,
  } as Response
}

describe('createApiClient chat', () => {
  it('parses an answered result', async () => {
    const body = { status: 'answered', answer: 'hi', citations: [{ url: 'https://a.example' }] }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a needs_clarification result', async () => {
    const body = { status: 'needs_clarification', question: 'which one?' }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a needs_confirmation result', async () => {
    const body = {
      status: 'needs_confirmation',
      plan: { action_name: 'delete_item', action_args: {}, sensitivity: 'L2', plan_id: 'p1' },
    }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a needs_verification result', async () => {
    const body = {
      status: 'needs_verification',
      plan: {
        action_name: 'checkout',
        action_args: {},
        sensitivity: 'L3',
        plan_id: 'p2',
        consequences: ['charges card'],
        verification_required: true,
      },
    }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses an executed result', async () => {
    const body = { status: 'executed', result: { steps: [{ action: 'checkout', status_code: 200, ok: true }] } }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a refused result', async () => {
    const body = { status: 'refused', refusal_code: 'out_of_scope' }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a blocked result', async () => {
    const body = { status: 'blocked', refusal_code: 'guardrail' }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('omits the Authorization header when no serviceToken is provided', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'answered', answer: 'ok' }, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await client.chat('hello', hostContext)

    const [, init] = fetchImpl.mock.calls[0]
    expect((init.headers as Record<string, string>)['Authorization']).toBeUndefined()
  })

  it('sends the Authorization bearer header when a serviceToken is provided', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'answered', answer: 'ok' }, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example', serviceToken: 'secret-token' })

    await client.chat('hello', hostContext)

    const [, init] = fetchImpl.mock.calls[0]
    expect((init.headers as Record<string, string>)['Authorization']).toBe('Bearer secret-token')
  })

  it('throws an ApiClientError built from the error envelope on non-2xx responses', async () => {
    const errorBody = { error: { code: 'invalid_request', message: 'bad input' }, correlation_id: 'cid-1' }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(errorBody, { ok: false, status: 422 }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await expect(client.chat('hello', hostContext)).rejects.toMatchObject({
      code: 'invalid_request',
      message: 'bad input',
      correlationId: 'cid-1',
    })
    await expect(client.chat('hello', hostContext)).rejects.toBeInstanceOf(ApiClientError)
  })

  it('throws an invalid_response ApiClientError when a 2xx body is malformed JSON', async () => {
    const malformedResponse = {
      ok: true,
      status: 200,
      statusText: 'OK',
      json: async () => {
        throw new SyntaxError('Unexpected token in JSON')
      },
    } as unknown as Response
    const fetchImpl = vi.fn().mockResolvedValue(malformedResponse)
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await expect(client.chat('hello', hostContext)).rejects.toMatchObject({
      code: 'invalid_response',
      message: 'Malformed response from co-pilot',
    })
    await expect(client.chat('hello', hostContext)).rejects.toBeInstanceOf(ApiClientError)
  })

  it('throws a network_error ApiClientError when fetch rejects', async () => {
    const fetchImpl = vi.fn().mockRejectedValue(new TypeError('failed to fetch'))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await expect(client.chat('hello', hostContext)).rejects.toMatchObject({
      code: 'network_error',
      message: 'Could not reach co-pilot',
    })
  })
})

describe('createApiClient confirm', () => {
  it('posts to /v1/confirm/{planId} with the encoded plan id and omits code when undefined', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'executed', result: { steps: [] } }, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await client.confirm('plan/with slash', hostContext)

    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('https://api.example/v1/confirm/plan%2Fwith%20slash')
    const body = JSON.parse(init.body as string)
    expect(body).toEqual({ host_context: hostContext })
    expect(body.code).toBeUndefined()
  })

  it('includes the code when provided', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'executed', result: { steps: [] } }, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await client.confirm('p1', hostContext, '123456')

    const [, init] = fetchImpl.mock.calls[0]
    const body = JSON.parse(init.body as string)
    expect(body).toEqual({ host_context: hostContext, code: '123456' })
  })
})
