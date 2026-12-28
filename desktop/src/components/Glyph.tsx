/** The core in its ring, as it stands near the clock and on the desktop. The sign of NEXUS. */
export function Glyph({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" strokeWidth={7} aria-hidden>
      <path d="M43.8 7.8A27 27 0 0 1 43.8 56.200M20.200 56.200A27 27 0 0 1 20.200 7.800" stroke="var(--color-cyan)" />
      <path d="M27.800 5.300A27 27 0 0 1 36.200 5.300M36.200 58.700A27 27 0 0 1 27.800 58.700" stroke="var(--color-amber)" />
      <circle cx="32" cy="32" r="11" fill="var(--color-cyan)" />
    </svg>
  )
}
