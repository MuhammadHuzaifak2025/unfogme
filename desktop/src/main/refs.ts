import { realpathSync } from 'node:fs'
import { isAbsolute, relative, resolve, sep } from 'node:path'

/** A vscode:// link for "path:line", or null unless it is an existing file inside the repo. */
export function editorUrl(repo: string, ref: string): string | null {
  const match = /^(.+?):(\d+)(?:-\d+)?$/.exec(ref)
  if (!match) return null
  try {
    const root = realpathSync(repo)
    // realpath also rejects links that point outside the repo.
    const file = realpathSync(resolve(root, match[1]))
    const inside = relative(root, file)
    if (!inside || inside === '..' || inside.startsWith(`..${sep}`) || isAbsolute(inside)) return null
    const path = file.split(sep).map(encodeURIComponent).join('/').replace(/^([A-Za-z])%3A/, '$1:')
    return `vscode://file/${path}:${match[2]}`
  } catch {
    return null
  }
}
