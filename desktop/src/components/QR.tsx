import { useMemo } from 'react'
import { encode } from 'uqr'

/** A code for the camera of a phone. It is drawn here: what it says never leaves this window. */
export function QR({ text, label, size = 212 }: { text: string; label: string; size?: number }) {
  const { path, cells } = useMemo(() => {
    // Four empty squares all around: a camera needs them to find the code.
    const { data, size: cells } = encode(text, { ecc: 'M', border: 4 })
    let path = ''
    data.forEach((row, y) => row.forEach((dark, x) => {
      if (dark) path += `M${x} ${y}h1v1h-1z`
    }))
    return { path, cells }
  }, [text])
  return (
    <svg role="img" aria-label={label} viewBox={`0 0 ${cells} ${cells}`} width={size} height={size} shapeRendering="crispEdges" className="shrink-0 rounded-row bg-white">
      <path d={path} className="fill-void" />
    </svg>
  )
}
