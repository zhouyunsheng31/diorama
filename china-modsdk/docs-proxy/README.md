# 网易中国版 ModSDK 文档代理

为不能直接访问网易开发者官网的个人 GPT / API 客户端提供**按需读取官方页面**的 HTTPS 接口。它不抓取或存储整站，也不把代理响应作为本地文档副本；每次请求从官网取一页正文并附上来源 URL。

## 安全边界

- 仅接受 `https://mc.163.com/newdev/docs/` 下的网页。
- 拒绝其他域名、协议、端口及目录；上游重定向也要重新经过同一校验。
- 限制单页大小、输出长度、重定向次数和上游超时。
- 必须配置 `DOCS_PROXY_TOKEN`，调用者通过 Bearer token 认证。
- 返回 CORS 头以允许 GPT Action / 浏览器客户端调用；不要把 token 放在 URL 或前端网页。

## 本地测试

需要 Node.js 18+，无第三方依赖：

```sh
cd china-modsdk/docs-proxy
node --test
```

本地运行可用 Vercel CLI：

```sh
npx vercel dev
```

并在本地 `.env.local`（不要提交）中配置随机生成的 `DOCS_PROXY_TOKEN`。

## Vercel 部署

这是一个最小 Next.js 项目。将此目录作为 Vercel 项目 Root Directory，Framework 选择 Next.js。部署前在 Vercel 项目环境变量中设置 `DOCS_PROXY_TOKEN` 为随机生成的长密钥，并重新部署。不要把密钥提交到 Git。

部署后：

```http
GET https://<your-vercel-host>/api/page?path=%2Fguide%2Fpython-scripting.html
Authorization: Bearer <DOCS_PROXY_TOKEN>
```

`path` 可以是 `/guide/python-scripting.html`，也可以是完整的官网文档 URL。响应 JSON 包含 `title`、`source`、`fetched_at` 和 `text`。

- API 说明：`/api/openapi`（由代理动态生成，servers 自动指向当前部署域名）
- 官方文档首页：<https://mc.163.com/newdev/docs/>

## GPT Action 配置提示

将 `https://<your-vercel-host>/api/openapi` 导入 GPT Actions，Authentication 选 Bearer，填入 `DOCS_PROXY_TOKEN`。模型可先请求 `/api/page?path=/guide/python-scripting.html` 获取脚本开发文档，再用响应中的官方链接继续读取其他页面。
