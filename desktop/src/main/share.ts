import type { ShareResult } from '../shared/types'

/** A window names only a question; the backend picks the file, and only that file is revealed. */
export async function shareCard(
  queryId: unknown,
  share: (queryId: string) => Promise<ShareResult>,
  reveal: (path: string) => void
): Promise<ShareResult> {
  if (typeof queryId !== 'string' || !/^[0-9a-f]{32}$/.test(queryId)) return { path: null, error: 'Unknown card' }
  const result = await share(queryId)
  if (result.path) reveal(result.path)
  return result
}
