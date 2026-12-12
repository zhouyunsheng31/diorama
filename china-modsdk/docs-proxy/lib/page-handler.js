const BASE_URL = 'https://mc.163.com/newdev/docs/';
const ALLOWED_HOST = 'mc.163.com';
const MAX_HTML_BYTES = 1_500_000;
const MAX_TEXT_CHARS = 80_000;
const CACHE_SECONDS = 300;

function getQuery(req, name) {
  const value = req.query && req.query[name];
  return Array.isArray(value) ? value[0] : value;
}

function resolveDocsUrl(value) {
  if (typeof value !== 'string' || !value.trim()) {
    throw new Error('Provide a docs path in the path query parameter.');
  }

  let url;
  try {
    if (/^https?:\/\//i.test(value)) {
      url = new URL(value);
    } else {
      const path = value.replace(/^\/+/, '');
      url = path.startsWith('newdev/docs/')
        ? new URL(`https://${ALLOWED_HOST}/${path}`)
        : new URL(path, BASE_URL);
    }
  } catch (_) {
    throw new Error('Invalid documentation URL.');
  }

  if (url.protocol !== 'https:' || url.hostname !== ALLOWED_HOST || url.port) {
    throw new Error('Only https://mc.163.com documentation pages are allowed.');
  }
  if (!url.pathname.startsWith('/newdev/docs/')) {
    throw new Error('Only pages below /newdev/docs/ are allowed.');
  }
  if (url.username || url.password) {
    throw new Error('Credentials in the URL are not allowed.');
  }

  return url;
}

function decodeEntities(text) {
  const named = {
    amp: '&', apos: "'", gt: '>', lt: '<', nbsp: ' ', quot: '"',
    ndash: '–', mdash: '—', lsquo: '‘', rsquo: '’', ldquo: '“', rdquo: '”',
    bull: '•', copy: '©', reg: '®', trade: '™', times: '×', nbsp: ' ',
  };
  return text.replace(/&(#x[0-9a-f]+|#\d+|[a-z][a-z0-9]+);/gi, (match, code) => {
    if (code[0] === '#') {
      const hex = code[1].toLowerCase() === 'x';
      const number = Number.parseInt(code.slice(hex ? 2 : 1), hex ? 16 : 10);
      try {
        return Number.isFinite(number) ? String.fromCodePoint(number) : match;
      } catch (_) {
        return match;
      }
    }
    return Object.prototype.hasOwnProperty.call(named, code)
      ? named[code]
      : match;
  });
}

function htmlToText(html) {
  let content = String(html || '');
  const mainMatch = content.match(/<main\b[\s\S]*?<\/main>/i)
    || content.match(/<div\b[^>]*id=["']VPContent["'][^>]*>[\s\S]*$/i);
  if (mainMatch) content = mainMatch[0];

  content = content
    .replace(/<(script|style|noscript|svg|iframe|nav|header|footer)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, ' ')
    .replace(/<!--([\s\S]*?)-->/g, ' ')
    .replace(/<br\s*\/?\s*>/gi, '\n')
    .replace(/<\/(p|div|section|article|main|h[1-6]|pre|blockquote|tr|ul|ol|table)\s*>/gi, '\n')
    .replace(/<h([1-6])\b[^>]*>/gi, (_match, level) => `${'#'.repeat(Number(level))} `)
    .replace(/<li\b[^>]*>/gi, '\n- ')
    .replace(/<pre\b[^>]*>/gi, '\n```\n')
    .replace(/<\/pre\s*>/gi, '\n```\n')
    .replace(/<[^>]+>/g, ' ');

  content = decodeEntities(content)
    .replace(/[\t\f\v ]+\n/g, '\n')
    .replace(/\n[\t ]+/g, '\n')
    .replace(/[\t ]{2,}/g, ' ')
    .replace(/\n{3,}/g, '\n\n')
    .trim();

  return content.length > MAX_TEXT_CHARS
    ? `${content.slice(0, MAX_TEXT_CHARS)}\n\n[截断：页面正文超过 ${MAX_TEXT_CHARS} 个字符]`
    : content;
}

function getTitle(html, url) {
  const title = String(html || '').match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  return title ? decodeEntities(title[1].replace(/<[^>]+>/g, '').trim()) : url.pathname;
}

async function fetchOfficialPage(initialUrl) {
  let url = initialUrl;
  for (let redirects = 0; redirects <= 3; redirects += 1) {
    const response = await fetch(url.toString(), {
      headers: { 'User-Agent': 'Diorama-Docs-Reader/1.0 (+official-docs proxy)' },
      redirect: 'manual',
      signal: AbortSignal.timeout(8_000),
    });

    if ([301, 302, 303, 307, 308].includes(response.status)) {
      const location = response.headers.get('location');
      if (!location || redirects === 3) throw new Error('Too many or invalid upstream redirects.');
      url = resolveDocsUrl(new URL(location, url).toString());
      continue;
    }

    if (!response.ok) throw new Error(`Official site returned HTTP ${response.status}.`);
    const contentType = response.headers.get('content-type') || '';
    if (!contentType.toLowerCase().includes('text/html')) {
      throw new Error('The requested URL did not return an HTML documentation page.');
    }
    const html = await response.text();
    if (Buffer.byteLength(html, 'utf8') > MAX_HTML_BYTES) {
      throw new Error('The upstream page exceeds the proxy size limit.');
    }
    return { html, url: response.url || url.toString() };
  }
  throw new Error('Could not fetch the official documentation page.');
}

async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Authorization, Content-Type');
  res.setHeader('Access-Control-Max-Age', '86400');

  if (req.method === 'OPTIONS') return res.status(204).end();
  if (req.method !== 'GET') {
    res.setHeader('Allow', 'GET, OPTIONS');
    return res.status(405).json({ error: 'Method not allowed.' });
  }

  const expectedToken = process.env.DOCS_PROXY_TOKEN;
  if (!expectedToken) {
    return res.status(503).json({ error: 'Documentation proxy is not configured.' });
  }
  const authorization = req.headers.authorization || '';
  if (authorization !== `Bearer ${expectedToken}`) {
    return res.status(401).json({ error: 'Missing or invalid bearer token.' });
  }

  let url;
  try {
    url = resolveDocsUrl(getQuery(req, 'path'));
  } catch (error) {
    return res.status(400).json({ error: error.message });
  }

  try {
    const { html, url: finalUrl } = await fetchOfficialPage(url);
    res.setHeader('Cache-Control', `s-maxage=${CACHE_SECONDS}, stale-while-revalidate=3600`);
    return res.status(200).json({
      title: getTitle(html, url),
      source: finalUrl,
      fetched_at: new Date().toISOString(),
      text: htmlToText(html),
    });
  } catch (error) {
    return res.status(502).json({ error: error.message || 'Could not fetch the official documentation.' });
  }
}

module.exports = handler;
module.exports.resolveDocsUrl = resolveDocsUrl;
module.exports.htmlToText = htmlToText;
module.exports.getTitle = getTitle;
