import { useEffect, useId, useState } from 'react'

/** Labels in order, for when the diagram does not parse. */
export function diagramLabels(source: string): string[] {
  return [...new Set([...source.matchAll(/[[({]"([^"]+)"[\])}]/g)].map((match) => match[1]))]
}

export function Diagram({ source }: { source: string }) {
  const id = `diagram-${useId().replace(/\W/g, '')}`
  const [result, setResult] = useState<{ source: string; svg: string | null } | null>(null)

  useEffect(() => {
    let current = true
    void (async () => {
      let svg: string | null = null
      try {
        const { default: mermaid } = await import('mermaid')
        // The source is model output: strict mode encodes HTML in labels and disables click handlers.
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: 'strict',
          theme: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'neutral'
        })
        if (await mermaid.parse(source, { suppressErrors: true })) svg = (await mermaid.render(id, source)).svg
      } catch {
        svg = null
      }
      if (current) setResult({ source, svg })
    })()
    return () => {
      current = false
    }
  }, [id, source])

  if (result?.source !== source) return null
  if (result.svg) return <div className="diagram" dangerouslySetInnerHTML={{ __html: result.svg }} />
  return <p className="diagram-fallback">{diagramLabels(source).join(' → ')}</p>
}
