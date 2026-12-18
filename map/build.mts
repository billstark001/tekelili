import { copyFileSync } from 'node:fs'

for (const file of ['index.html', 'map.css', '../assets/icon.svg']) {
  copyFileSync(file, '../target/map/' + file.split('/').at(-1))
}
