// Vite 插件入口：mock 模式下在 dev server 中拦截 /api/* 请求，
// 由 mock/handlers.ts 返回模拟响应，仅在开发服务运行。

import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Connect, Plugin } from 'vite'
import { handleMock, MockHttpError, type MockResult } from './handlers'

function readBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = []
    req.on('data', chunk => chunks.push(chunk))
    req.on('end', () => {
      if (!chunks.length) return resolve({})
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8')))
      } catch {
        resolve({})
      }
    })
    req.on('error', reject)
  })
}

function send(res: ServerResponse, result: MockResult): void {
  res.statusCode = result.status
  res.setHeader('content-type', 'application/json; charset=utf-8')
  if (result.cookies?.length) res.setHeader('set-cookie', result.cookies)
  res.end(JSON.stringify(result.body))
}

const middleware: Connect.NextHandleFunction = (req, res, next) => {
  if (!req.url || !req.url.startsWith('/api/') || !req.method) {
    next()
    return
  }
  void (async () => {
    const url = new URL(req.url!, 'http://mock.local')
    const body = req.method === 'GET' || req.method === 'HEAD'
      ? {}
      : await readBody(req)
    const cookies = Object.fromEntries((req.headers.cookie ?? '').split(/;\s*/)
      .map(value => value.split('=', 2)).filter(parts => parts.length === 2))
    const csrf = req.headers['x-csrf-token']
    send(res, handleMock({ method: req.method!, url, body, cookies,
      csrf: typeof csrf === 'string' ? csrf : undefined }))
  })().catch(error => {
    if (error instanceof MockHttpError) {
      send(res, { status: error.status, body: { code: error.status, message: error.message, data: null } })
      return
    }
    console.error('[mock] 处理请求失败：', req.url, error)
    next(error)
  })
}

export function mockApiServer(): Plugin {
  return {
    name: 'xiuxian-api-mock',
    configureServer(server) {
      server.middlewares.use(middleware)
    },
  }
}
