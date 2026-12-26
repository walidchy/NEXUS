import { motion } from 'motion/react'
import { PlugZap, RotateCw } from 'lucide-react'
import { Button } from '@/components/ui'
import { Core } from '@/core/Core'
import { MOVE } from '@/lib/motion'
import { shell } from '@/lib/shell'
import { start, useStore } from '@/state/store'

/** Shown until the service answers. The three lines are what is really being waited for. */
export function Boot() {
  return (
    <div className="relative grid h-full place-items-center" role="status">
      <Core phase="understanding" labels={false} />
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ ...MOVE, delay: 0.25 }} className="absolute bottom-[12%] text-center">
        <p className="wide text-title font-medium">Starting NEXUS</p>
        <p className="mt-1.5 text-body text-soft">Opening the database and looking at this computer</p>
      </motion.div>
    </div>
  )
}

export function Recovery() {
  const { link, problem } = useStore((state) => state)
  const refused = link === 'refused'
  return (
    <div className="relative grid h-full place-items-center" role="alert">
      <Core phase="failed" labels={false} />
      <div className="absolute bottom-[10%] max-w-md px-6 text-center">
        <PlugZap className="mx-auto text-red" size={22} aria-hidden />
        <p className="wide mt-3 text-title font-medium">{refused ? 'This window has no key' : 'NEXUS does not answer'}</p>
        <p className="mt-2 text-body text-soft">{problem}</p>
        {!refused && <p className="mt-2 text-body text-soft">Programs it started keep running, and nothing you saved is lost.</p>}
        <div className="mt-5 flex justify-center gap-2">
          <Button tone="main" icon={RotateCw} onClick={() => void start()}>Try again</Button>
          <Button onClick={() => void shell.restartService()}>Restart the service</Button>
        </div>
      </div>
    </div>
  )
}
