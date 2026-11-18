import { afterEach, describe, expect, it, vi } from 'vitest'
import { parseSSEFrame, streamSSE } from './useSSE'

describe('parseSSEFrame', () => {
  it('解析事件名与 JSON 数据', () => {
    expect(parseSSEFrame('event: token\ndata: {"delta":"你好"}')).toEqual({
      event: 'token',
      data: { delta: '你好' },
    })
  })

  it('合并多行 data', () => {
    const frame = parseSSEFrame('event: token\ndata: line1\ndata: line2')
    expect(frame).toEqual({ event: 'token', data: 'line1\nline2' })
  })

  it('忽略注释行并使用默认事件名', () => {
    expect(parseSSEFrame(': ping - 2026-11-17\n\ndata: hello')).toEqual({
      event: 'message',
      data: 'hello',
    })
  })

  it('没有 data 时返回 null', () => {
    expect(parseSSEFrame('event: ping')).toBeNull()
    expect(parseSSEFrame('')).toBeNull()
  })

  it('兼容 CRLF 换行', () => {
    expect(parseSSEFrame('event: done\r\ndata: {"ok":true}\r\n')).toEqual({
      event: 'done',
      data: { ok: true },
    })
  })

  it('非 JSON 的 data 原样返回', () => {
    expect(parseSSEFrame('data: plain text')).toEqual({ event: 'message', data: 'plain text' })
  })

  it('数据内包含冒号时不被截断', () => {
    expect(parseSSEFrame('data: {"url":"https://mp.weixin.qq.com/s/x"}')).toEqual({
      event: 'message',
      data: { url: 'https://mp.weixin.qq.com/s/x' },
    })
  })
})

function mockFetch(chunks: string[]): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => {
      const encoder = new TextEncoder()
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          chunks.forEach((chunk) => controller.enqueue(encoder.encode(chunk)))
          controller.close()
        },
      })
      return new Response(body, { status: 200 })
    }),
  )
}

describe('streamSSE', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('按空行分帧并处理半包', async () => {
    mockFetch([
      'event: meta\ndata: {"message_id":"m1"}\n\n',
      'event: token\r\ndata: {"delta":"你',
      '好"}\r\n\r\n',
      'event: done\ndata: {"finish_reason":"stop"}\n\n',
    ])

    const events: Array<[string, any]> = []
    await streamSSE('/sessions/s1/messages', { content: 'hi' }, (event, data) => {
      events.push([event, data])
    })

    expect(events).toEqual([
      ['meta', { message_id: 'm1' }],
      ['token', { delta: '你好' }],
      ['done', { finish_reason: 'stop' }],
    ])
  })

  it('结尾没有空行时也会刷新最后一帧', async () => {
    mockFetch(['event: done\ndata: {"ok":true}'])

    const events: string[] = []
    await streamSSE('/x', {}, (event) => {
      events.push(event)
    })

    expect(events).toEqual(['done'])
  })

  it('非 2xx 抛出后端 detail', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ detail: '会话不存在' }), { status: 404 })),
    )

    await expect(streamSSE('/x', {}, () => {})).rejects.toThrow('会话不存在')
  })

  it('忽略注释帧（心跳）', async () => {
    mockFetch([': ping - 1\n\n', 'event: token\ndata: {"delta":"a"}\n\n'])

    const events: string[] = []
    await streamSSE('/x', {}, (event) => {
      events.push(event)
    })

    expect(events).toEqual(['token'])
  })
})
