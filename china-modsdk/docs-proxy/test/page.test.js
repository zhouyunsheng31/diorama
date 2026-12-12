const test = require('node:test');
const assert = require('node:assert/strict');
const handler = require('../lib/page-handler');
const openapi = require('../lib/openapi-handler');

function responseRecorder() {
  const headers = {};
  return {
    headers,
    statusCode: 200,
    body: undefined,
    ended: false,
    setHeader(name, value) { headers[name.toLowerCase()] = value; return this; },
    status(code) { this.statusCode = code; return this; },
    json(value) { this.body = value; return this; },
    end() { this.ended = true; return this; },
  };
}

test('builds a GPT Action OpenAPI schema for the request host', () => {
  const spec = openapi.makeSpec('proxy.example.vercel.app');
  assert.equal(spec.openapi, '3.1.0');
  assert.equal(spec.servers[0].url, 'https://proxy.example.vercel.app');
  assert.ok(spec.paths['/api/page'].get);
  assert.ok(spec.components.securitySchemes.BearerAuth);
  assert.equal(openapi.makeSpec('bad/host').servers[0].url, 'https://diorama-sdk-docs-proxy.vercel.app');
});

test('OpenAPI uses the public request alias instead of the protected deployment hostname', () => {
  const oldVercelUrl = process.env.VERCEL_URL;
  const oldProductionUrl = process.env.VERCEL_PROJECT_PRODUCTION_URL;
  process.env.VERCEL_URL = 'diorama-sdk-docs-proxy-14y5id492-shadow-b686.vercel.app';
  process.env.VERCEL_PROJECT_PRODUCTION_URL = 'diorama-sdk-docs-proxy.vercel.app';
  const res = responseRecorder();
  openapi({ method: 'GET', headers: { host: 'diorama-sdk-docs-proxy.vercel.app' } }, res);
  assert.equal(res.body.servers[0].url, 'https://diorama-sdk-docs-proxy.vercel.app');
  if (oldVercelUrl === undefined) delete process.env.VERCEL_URL;
  else process.env.VERCEL_URL = oldVercelUrl;
  if (oldProductionUrl === undefined) delete process.env.VERCEL_PROJECT_PRODUCTION_URL;
  else process.env.VERCEL_PROJECT_PRODUCTION_URL = oldProductionUrl;
});

test('accepts only official docs pages', () => {
  const url = handler.resolveDocsUrl('/guide/python-scripting.html');
  assert.equal(url.href, 'https://mc.163.com/newdev/docs/guide/python-scripting.html');
  assert.throws(() => handler.resolveDocsUrl('https://example.com/newdev/docs/a'), /Only https/);
  assert.throws(() => handler.resolveDocsUrl('http://mc.163.com/newdev/docs/a'), /Only https/);
  assert.throws(() => handler.resolveDocsUrl('https://mc.163.com/newdev/docs/../private'), /Only pages/);
});

test('extracts title and readable text while removing scripts', () => {
  const html = '<html><head><title>SDK &amp; API</title></head><body><main><h1>方块调色板</h1><p>读取 &lt;区域&gt;。</p><script>ignoreMe()</script></main></body></html>';
  assert.equal(handler.getTitle(html, new URL('https://mc.163.com/newdev/docs/')), 'SDK & API');
  const text = handler.htmlToText(html);
  assert.match(text, /# 方块调色板/);
  assert.match(text, /读取 <区域>。/);
  assert.doesNotMatch(text, /ignoreMe/);
});

test('requires a token and only permits GET/OPTIONS', async () => {
  const oldToken = process.env.DOCS_PROXY_TOKEN;
  delete process.env.DOCS_PROXY_TOKEN;
  const req = { method: 'GET', query: { path: '/guide/python-scripting.html' }, headers: {} };
  const res = responseRecorder();
  await handler(req, res);
  assert.equal(res.statusCode, 503);

  process.env.DOCS_PROXY_TOKEN = 'test-token';
  const unauthorized = responseRecorder();
  await handler(req, unauthorized);
  assert.equal(unauthorized.statusCode, 401);

  const methodNotAllowed = responseRecorder();
  await handler({ method: 'POST', headers: {} }, methodNotAllowed);
  assert.equal(methodNotAllowed.statusCode, 405);

  const preflight = responseRecorder();
  await handler({ method: 'OPTIONS', headers: {} }, preflight);
  assert.equal(preflight.statusCode, 204);
  assert.equal(preflight.ended, true);

  if (oldToken === undefined) delete process.env.DOCS_PROXY_TOKEN;
  else process.env.DOCS_PROXY_TOKEN = oldToken;
});

test('returns page text and source URL for authorized requests', async (t) => {
  const oldToken = process.env.DOCS_PROXY_TOKEN;
  process.env.DOCS_PROXY_TOKEN = 'test-token';
  const originalFetch = global.fetch;
  global.fetch = async (url) => ({
    ok: true,
    status: 200,
    url: String(url),
    headers: new Headers({ 'content-type': 'text/html; charset=utf-8' }),
    text: async () => '<html><head><title>ModSDK 文档</title></head><body><main><h1>客户端接口</h1><p>测试正文</p></main></body></html>',
  });
  t.after(() => {
    global.fetch = originalFetch;
    if (oldToken === undefined) delete process.env.DOCS_PROXY_TOKEN;
    else process.env.DOCS_PROXY_TOKEN = oldToken;
  });

  const res = responseRecorder();
  await handler({
    method: 'GET',
    query: { path: '/guide/python-scripting.html' },
    headers: { authorization: 'Bearer test-token' },
  }, res);

  assert.equal(res.statusCode, 200);
  assert.equal(res.body.title, 'ModSDK 文档');
  assert.equal(res.body.source, 'https://mc.163.com/newdev/docs/guide/python-scripting.html');
  assert.match(res.body.text, /测试正文/);
  assert.match(res.headers['cache-control'], /s-maxage/);
});
