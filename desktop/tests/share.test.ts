import { describe, expect, it, vi } from 'vitest'
import { shareCard } from '../src/main/share'

const id = 'a'.repeat(32)

describe('shareCard', () => {
  it('reveals the file the backend saved', async () => {
    const reveal = vi.fn()
    const share = vi.fn().mockResolvedValue({ path: 'C:\\shares\\a.md', error: null })
    await shareCard(id, share, reveal)
    expect(share).toHaveBeenCalledWith(id)
    expect(reveal).toHaveBeenCalledWith('C:\\shares\\a.md')
  })

  it('reveals nothing when saving fails', async () => {
    const reveal = vi.fn()
    const result = await shareCard(id, async () => ({ path: null, error: 'gone' }), reveal)
    expect(result.error).toBe('gone')
    expect(reveal).not.toHaveBeenCalled()
  })

  it.each(['../x', 'C:\\Windows\\x.md', '', undefined, 7])('passes on only a question id, not %s', async (value) => {
    const share = vi.fn()
    expect((await shareCard(value, share, vi.fn())).error).toBeTruthy()
    expect(share).not.toHaveBeenCalled()
  })
})
