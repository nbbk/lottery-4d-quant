import { mkdir, writeFile } from 'node:fs/promises'
import { build } from 'vite'

// Bundle the same Vue component as the authenticated site for offline file:// use.
const result = await build({
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    write: false,
    lib: { entry: 'scripts/exclusion-entry.js', name: 'CodeExclusion', formats: ['iife'] },
  },
})
const output = (Array.isArray(result) ? result[0] : result).output
const js = output.find(item => item.type === 'chunk')?.code
const css = output.find(item => item.fileName.endsWith('.css'))?.source
if (!js || !css) throw new Error('Missing offline page assets')
const body = '<!doctype html><html lang="zh-CN"><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width,initial-scale=1">' +
  '<title>组码排除 · 四位量化研究</title><style>' +
  'body{max-width:1100px;margin:20px auto;padding:0 12px;background:#f4f6fa;font:15px system-ui,sans-serif}' +
  'h1{font-size:21px;color:#182133}' + css + '</style>' +
  '<h1>组码排除 · 离线版</h1><main id="app"></main><script>' +
  js.replace(/<\/script/gi, '<\\/script') + '</script></html>'
await mkdir('dist', { recursive: true })
await writeFile('dist/Lottery4D-Exclude.html', body)
