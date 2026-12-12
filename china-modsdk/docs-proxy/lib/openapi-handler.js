function makeSpec(host) {
  const safeHost = typeof host === 'string' && /^[a-z0-9.-]+(?::\d+)?$/i.test(host)
    ? host
    : 'diorama-sdk-docs-proxy.vercel.app';
  return {
    openapi: '3.1.0',
    info: {
      title: 'NetEase Minecraft China ModSDK Docs Reader',
      version: '1.0.0',
      description: 'Fetch one page at a time from official NetEase developer documentation. Only HTTPS pages under mc.163.com/newdev/docs/ are allowed; responses include the official source URL.',
    },
    servers: [{ url: `https://${safeHost}` }],
    security: [{ BearerAuth: [] }],
    components: {
      securitySchemes: {
        BearerAuth: { type: 'http', scheme: 'bearer', bearerFormat: 'DOCS_PROXY_TOKEN' },
      },
    },
    paths: {
      '/api/page': {
        get: {
          operationId: 'readOfficialModSdkDocsPage',
          summary: 'Read one official NetEase developer documentation page',
          description: 'The path may be a path below /newdev/docs/ (for example /guide/python-scripting.html) or a full https://mc.163.com/newdev/docs/... URL. Other hosts and paths are rejected.',
          parameters: [{
            name: 'path',
            in: 'query',
            required: true,
            description: 'Official documentation path or full URL under https://mc.163.com/newdev/docs/',
            schema: { type: 'string', minLength: 1, maxLength: 2048 },
            example: '/guide/python-scripting.html',
          }],
          responses: {
            '200': {
              description: 'Extracted documentation page',
              content: {
                'application/json': {
                  schema: {
                    type: 'object',
                    required: ['title', 'source', 'fetched_at', 'text'],
                    properties: {
                      title: { type: 'string' },
                      source: { type: 'string', format: 'uri' },
                      fetched_at: { type: 'string', format: 'date-time' },
                      text: { type: 'string', description: 'Extracted page text, capped at 80,000 characters.' },
                    },
                  },
                },
              },
            },
            '400': { description: 'Invalid or out-of-scope URL' },
            '401': { description: 'Missing or invalid bearer token' },
            '502': { description: 'Upstream documentation site unavailable' },
            '503': { description: 'Proxy secret is not configured' },
          },
        },
      },
    },
  };
}

module.exports = function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Authorization, Content-Type');
  if (req.method === 'OPTIONS') return res.status(204).end();
  if (req.method !== 'GET') return res.status(405).json({ error: 'Method not allowed.' });
  const host = (req.headers && req.headers.host)
    || process.env.VERCEL_PROJECT_PRODUCTION_URL
    || process.env.VERCEL_URL;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  return res.status(200).json(makeSpec(host));
};
module.exports.makeSpec = makeSpec;
