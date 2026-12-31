import { Check } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import type { Allowance } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt } from '@/state/store'
import { Button, Row } from './ui'

/** What macOS asks its user about NEXUS, by what it is for. The word that macOS itself has for it comes last. */
const ASKED: Record<Allowance['id'], { label: string; detail: string }> = {
  microphone: { label: 'Hear you', detail: 'So that you can call it by its name. macOS calls this' },
  accessibility: { label: 'Work in other programs', detail: 'It reads, presses and types in their windows for you. macOS calls this' },
  screen: { label: 'See a window', detail: 'It takes a picture when it needs one, and throws it away. Nothing is recorded, although macOS calls this' },
}

/** What its user does from macOS 27.3 on, where macOS puts no question about working in other programs. */
const BY_HAND = [
  'Press Allow. System Settings opens with a list.',
  'Press + below the list, and choose NEXUS. If it is in the list already, take it out with − first.',
  'Press Override System Protections, then OK beside each line. Or press Choose Apps, and name the few it may work in.',
  'Press Allow System & App Protection Override, and type the password of your Mac.',
]

/** The answer is given to macOS, in a window of its own. So it is looked up again until every one of them is a yes. */
export function Allowed() {
  const [round, setRound] = useState(0)
  const [given] = useLoad(() => api.get<Allowance[]>('/machine/permissions'), 'permissions', round)
  const rows = given.state === 'ready' ? given.data : []
  const waits = rows.some((row) => !row.given)
  useEffect(() => {
    if (!waits) return undefined
    const looks = setInterval(() => setRound((round) => round + 1), 2000)
    return () => clearInterval(looks)
  }, [waits])
  return (
    <div className="divide-y divide-line">
      {rows.map(({ id, given: yes, called, some, by_hand }) => (
        <div key={id}>
          <Row label={ASKED[id].label} detail={`${ASKED[id].detail} ${called}.${some ? ' You allowed it a few programs.' : ''}`}>
            {yes ? <span className="flex items-center gap-2 text-note text-cyan"><Check size={16} aria-hidden />Allowed</span> : <Button small onClick={() => void attempt(api.post(`/machine/permissions/${id}`)).then(() => setRound((round) => round + 1))}>{some ? 'Change' : 'Allow'}</Button>}
          </Row>
          {by_hand && !yes && !some && (
            <ol aria-label={`How to allow it: ${called}`} className="mb-4 max-w-brief list-decimal space-y-1.5 pl-5 text-note text-pretty text-soft">
              {BY_HAND.map((step) => <li key={step}>{step}</li>)}
            </ol>
          )}
        </div>
      ))}
    </div>
  )
}
