import { copyFileSync, mkdirSync } from 'node:fs'
import { build } from 'esbuild'

const output = '../target/map'
mkdirSync(output, { recursive: true })
await build({
  entryPoints: ['main.tsx'],
  outfile: output + '/map.js',
  bundle: true,
  target: 'es2024',
  format: 'esm',
  minify: true,
  legalComments: 'inline',
})
for (const file of ['index.html', 'map.css', '../assets/icon.svg']) {
  copyFileSync(file, output + '/' + file.split('/').at(-1))
}
