import { build, context } from 'esbuild'
import { mkdir, writeFile, readFile, readdir, unlink } from 'node:fs/promises'
import path from 'node:path'

const assets = 'dist/assets'
await mkdir(assets, { recursive: true })
const watch = process.argv.includes('--watch')
const options = {
  entryPoints: ['src/client.tsx', 'src/preferences.ts', 'src/style.css'],
  entryNames: '[name]-[hash]',
  outdir: assets,
  bundle: true,
  metafile: true,
  target: 'es2022',
  format: 'esm',
  minify: !watch,
  sourcemap: watch ? 'inline' : false,
  legalComments: 'eof',
  jsx: 'automatic',
  define: { 'process.env.NODE_ENV': JSON.stringify(watch ? 'development' : 'production') },
}

async function publish(bundle) {
  const outputs = Object.keys(bundle.metafile.outputs)
  const file = (name) =>
    '/' +
    path.relative(
      'dist',
      outputs.find((f) => path.basename(f).startsWith(name + '-')),
    )
  const html = `<!doctype html>
<html lang="en" data-mode="api" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>RailBind · Control plane</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 40 40'%3E%3Crect width='40' height='40' rx='9' fill='%23092a50'/%3E%3Cpath fill='%23a5dcff' d='M6 12 20 4l14 8-7 4-7-4-7 4v11l-7 4z'/%3E%3Cpath fill='%2335b9ff' d='m16 18 7-4 4 2 7-4v8l-11 6-7-4z'/%3E%3Cpath fill='%235389ff' d='m16 25 7 4 5-3 6 4-11 6-7-4z'/%3E%3C/svg%3E">
<script src="${file('preferences')}"></script>
<link rel="stylesheet" href="${file('style')}">
<script type="module" src="${file('client')}"></script>
</head>
<body><div id="root"></div><noscript>Enable JavaScript to use RailBind. RailBind için JavaScript'i etkinleştirin.</noscript></body>
</html>`
  await writeFile('dist/index.html', html)
  const notices = await Promise.all(['NOTICE', 'LICENSE', 'THIRD_PARTY_NOTICES.txt']
    .map(file => readFile('../' + file, 'utf8')))
  await writeFile('dist/assets/licenses.txt', notices.join('\n'))
  for (const name of await readdir(assets)) {
    if (
      /^(?:client|preferences|style)-[A-Z0-9]+\.(css|js)$/.test(name) &&
      !outputs.includes(assets + '/' + name)
    )
      await unlink(assets + '/' + name)
  }
}

if (watch) {
  const ctx = await context({
    ...options,
    plugins: [{
      name: 'publish-console',
      setup(builder) {
        builder.onEnd(async result => {
          if (result.errors.length) return
          await publish(result)
          console.log('Console rebuilt. Refresh the browser to load the new assets.')
        })
      },
    }],
  })
  await ctx.watch()
} else {
  await publish(await build(options))
}
