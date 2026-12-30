import { Sparkles, TriangleAlert } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useState } from 'react'
import { api } from '@/lib/api'
import { bytes } from '@/lib/format'
import { QUICK } from '@/lib/motion'
import { attempt, useStore } from '@/state/store'

/** Whoever says “later” is asked again at the next start, and not before. */
let later = false

/**
 * NEXUS changed its models, and somebody still has one of the old ones. The better one is offered here, on the first
 * page, and from the moment it has arrived NEXUS thinks with it.
 */
export function BetterMind() {
  const better = useStore((state) => state.mind?.better)
  const live = useStore((state) => (better ? state.downloads[better.pack] : undefined))
  const [away, setAway] = useState(later)
  const busy = live?.state === 'downloading' || live?.state === 'unpacking'
  const failed = live?.state === 'failed'
  const get = (): void => void attempt(api.post(`/downloads/${better?.pack}`))
  return (
    <AnimatePresence initial={false}>
      {better && (busy || !away) && (
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 4 }} transition={QUICK} className="pointer-events-auto mb-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 px-2 text-note" role="group" aria-label="A better model">
          {failed ? <TriangleAlert size={15} className="shrink-0 text-amber" aria-hidden /> : <Sparkles size={15} className="shrink-0 text-accent" aria-hidden />}
          {busy ? (
            <>
              <span className="min-w-0 flex-1 basis-80 text-soft" role="status">The better model is on its way. NEXUS goes on with the old one until it is here.</span>
              <span className="num shrink-0 text-ink">{bytes(live.done ?? 0)} of {bytes(live.total || better.bytes)}</span>
            </>
          ) : (
            <>
              <span className="min-w-0 flex-1 basis-80 text-soft">
                {failed ? live.error : `There is a model that answers faster and understands more. It is fetched once, ${bytes(better.bytes)}, and takes the place of the one you have.`}
              </span>
              <button type="button" onClick={get} className="press chosen shrink-0 rounded-control border px-2.5 py-1 text-note text-ink hover:bg-accent/15">{failed ? 'Try again' : 'Get it'}</button>
              <button type="button" onClick={() => { later = true; setAway(true) }} className="press shrink-0 rounded-control px-2 py-1 text-note text-soft hover:bg-raised hover:text-ink">Later</button>
            </>
          )}
        </motion.div>
      )}
    </AnimatePresence>
  )
}
