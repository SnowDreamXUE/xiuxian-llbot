// Vite 插件入口：mock 模式下在 dev server 中拦截 /api/* 请求，
// 由 mock/handlers.ts 的路由表返回模拟响应；仅存在于 node 侧，不进入浏览器构建产物。

import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Connect, Plugin } from 'vite'
import { MockHttpError, routes, type MockResult } from './handlers'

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
  for (const cookie of result.cookies ?? []) res.setHeader('set-cookie', cookie)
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
    for (const route of routes) {
      if (route.method !== req.method) continue
      const match = route.pattern.exec(url.pathname)
      if (!match) continue
      const params = (match.groups ?? {}) as Record<string, string>
      const result = await route.handler({ params, query: url.searchParams, body })
      send(res, result)
      return
    }
    send(res, { status: 404, body: { code: 404, message: '接口不存在：' + url.pathname, data: null } })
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
