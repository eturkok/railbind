// Generate the single-file edition separately. The HTTP build never imports its offline transport.
import { build } from 'esbuild'
import { createRequire } from 'node:module'
import { createHash } from 'node:crypto'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import path from 'node:path'
import { renderToStaticMarkup } from 'react-dom/server'
import { createElement } from 'react'

const offline = {
  name: 'offline',
  setup(build) {
    build.onResolve({ filter: /^\.\/transport\.ts$/ }, () => ({ path: path.resolve('src/offline.ts') }))
  },
}
async function bundle(config) {
  const result = await build({
    bundle: true, plugins: [offline], jsx: 'automatic', target: 'es2022', write: false, ...config,
  })
  return result.outputFiles[0].text
}
const server = await bundle({
  stdin: {
    resolveDir:process.cwd(),
    contents:"export { App } from './src/main.tsx'; export { request } from './src/offline.ts'",
  },
  platform:'node', format:'cjs', packages:'external',
})
const mod = { exports: {} }
new Function('module','require',server)(mod,createRequire(import.meta.url))
const {App,request} = mod.exports
const initial = { ...await request('state'), metrics: await request('metrics?hours=24') }
const fallback = renderToStaticMarkup(createElement(App, {initialPage:'home', initial}))
const client = await bundle({
  entryPoints:['src/client.tsx'], format:'iife', minify:true, legalComments:'eof',
  define:{'process.env.NODE_ENV':'"production"'},
})
const base = await readFile('dist/index.html','utf8')
const asset = async name => {
  const url = base.match(new RegExp('/assets/' + name + '-[A-Z0-9]+\\.(js|css)'))[0]
  return readFile('dist'+url,'utf8')
}
const preferences = await asset('preferences')
const css = await asset('style')
const scripts = [preferences,client].map(s => s.replace(/<\/script/gi,'<\\/script'))
const hashes = scripts.map(s => "'sha256-" + createHash('sha256').update(s).digest('base64') + "'").join(' ')
const csp = "default-src 'none'; script-src " + hashes + "; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"
const html = `<!doctype html>
<html lang="en" data-mode="offline" data-theme="light">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>RailBind 0.10.0 · Offline demo</title>
${base.match(/<link rel="icon".*?>/)[0]}
<script>${scripts[0]}</script>
<style>${css}</style>
</head>
<body>
<noscript><p class="sample-strip">Static preview. Open this file in a browser with JavaScript enabled to run tests. · Etkileşim için dosyayı JavaScript açık bir tarayıcıda açın.</p></noscript>
<div id="root">${fallback}</div>
<script>${scripts[1]}</script>
<pre hidden id="railbind-licenses">${(await readFile('dist/assets/licenses.txt', 'utf8'))
  .replaceAll('&', '&amp;').replaceAll('<', '&lt;')}</pre>
</body></html>`
await mkdir('../dist',{recursive:true})
await writeFile('../dist/RailBind_Demo.html',html)
