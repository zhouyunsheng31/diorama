import Head from 'next/head';

export default function Home() {
  return (
    <>
      <Head>
        <title>网易中国版 ModSDK 文档代理</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
      </Head>
      <main style={{ maxWidth: 760, margin: '4rem auto', padding: '0 1.25rem', font: '16px/1.7 system-ui, sans-serif' }}>
        <h1>网易中国版 ModSDK 文档读取代理</h1>
        <p>为个人 GPT / API 客户端按需读取网易官方开发者文档。代理仅允许访问 mc.163.com/newdev/docs 页面，不打包整站副本。</p>
        <p>请求 <code>GET /api/page?path=/guide/python-scripting.html</code>，并设置 <code>Authorization: Bearer &lt;DOCS_PROXY_TOKEN&gt;</code>。</p>
        <p>API 规格见 <a href="/api/openapi">/api/openapi</a>。</p>
        <p><a href="https://mc.163.com/newdev/docs/">网易官方文档首页</a></p>
      </main>
    </>
  );
}
