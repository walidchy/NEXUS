/** Twelve filings around a point, two of them drawn towards something. The sign of NEXUS. */
export function Glyph({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-hidden>
      {Array.from({ length: 12 }, (_, index) => (
        <path
          key={index}
          d="M32 7v11"
          transform={`rotate(${index * 30} 32 32)`}
          stroke={index === 1 || index === 2 ? 'var(--color-cyan)' : 'currentColor'}
          strokeWidth={4}
          strokeLinecap="round"
          opacity={index === 1 || index === 2 ? 1 : 0.55}
        />
      ))}
      <circle cx="32" cy="32" r="7.5" fill="var(--color-cyan)" />
    </svg>
  )
}
