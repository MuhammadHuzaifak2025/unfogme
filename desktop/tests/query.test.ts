import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { editorUrl } from '../src/main/refs'
import { applyQuery, idle } from '../src/renderer/src/query-state'

describe('editorUrl', () => {
  const base = mkdtempSync(join(tmpdir(), 'unfogme-'))
  const repo = join(base, 'repo')
  mkdirSync(join(repo, 'a b'), { recursive: true })
  writeFileSync(join(repo, 'a b', 'x#1.py'), '')
  writeFileSync(join(base, 'outside.py'), '')

  it('links to a file inside the repo', () => {
    expect(editorUrl(repo, 'a b/x#1.py:3-9')).toMatch(/^vscode:\/\/file\/.*\/repo\/a%20b\/x%231\.py:3$/)
  })

  it.each(['../outside.py:1', `${join(base, 'outside.py')}:1`, 'missing.py:1', 'no-line-number'])('refuses %s', (ref) => {
    expect(editorUrl(repo, ref)).toBeNull()
  })
})

describe('query state', () => {
  it('keeps the hits when the model fails', () => {
    const found = applyQuery(idle, {
      type: 'query.context',
      data: { query_id: '1', terms: [], hits: [{ path: 'a.py', line: 1, symbol: 'f' }] }
    })
    const failed = applyQuery(found, { type: 'query.error', data: { query_id: '1', code: 'harness', message: 'no' } })
    expect(failed.hits).toHaveLength(1)
    expect(failed.message).toBe('no')
  })
})
