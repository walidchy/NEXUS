import { motion } from 'motion/react'
import { ArrowRight, Check, CloudOff, Download } from 'lucide-react'
import { type SubmitEvent, useState } from 'react'
import { Allowed } from '@/components/Allowed'
import { Always, Trust } from '@/components/Trust'
import { Button, cx, INPUT, Switch } from '@/components/ui'
import { Core } from '@/core/Core'
import { api } from '@/lib/api'
import { bytes } from '@/lib/format'
import { MOVE } from '@/lib/motion'
import { useSystem } from '@/lib/system'
import type { Download as Pack, Settings } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, change, open, useStore } from '@/state/store'

/**
 * The first minute, in three questions: a name, how much NEXUS may do without asking, and who thinks. Everything
 * else has a default and waits in Settings. The microphone is not asked for here: it is offered once, in so many
 * words, above the line to write on. A Mac has questions of its own, and they come together in one step.
 */
export function Welcome() {
  const [step, setStep] = useState(0)
  const [name, setName] = useState('')
  const [trust, setTrust] = useState<Settings['trust']>('full')
  const [hands, setHands] = useState(true)
  const { mac, hands: handy } = useSystem()
  const steps = mac ? ['name', 'trust', 'macOS', 'mind'] : ['name', 'trust', 'mind']
  const at = steps[step]
  const version = useStore((state) => state.changes.downloads)
  const live = useStore((state) => state.downloads)
  const [packs] = useLoad(() => api.get<Pack[]>('/downloads'), 'welcome', version)
  const end = (): void => useStore.setState({ firstRun: false })
  const next = (): void => setStep(step + 1)
  // One model is offered, not a list: the one that fits the memory of this computer.
  const fitting = useStore((state) => state.mind?.suited.pack) ?? 'mind-quick'
  const pack = packs.state === 'ready' ? packs.data.find((found) => found.id === fitting) : undefined
  const { state, done, total } = { state: 'missing', done: 0, total: 0, ...pack, ...(pack ? live[pack.id] : {}) }
  const busy = state === 'downloading' || state === 'unpacking'
  const get = async (wanted: Pack): Promise<void> => {
    await attempt(api.post(`/downloads/${wanted.id}`))
    await change({ model: { provider: 'local', name: wanted.id } })
  }

  return (
    <div className="relative h-full overflow-hidden">
      <div className="absolute inset-0 max-md:opacity-30 md:left-[38%]"><Core phase={busy ? 'executing' : 'idle'} labels={false} /></div>
      <div className="relative flex h-full max-w-xl flex-col justify-center px-12 max-md:px-6">
        <ol className="mb-8 flex gap-1.5" aria-label={`Step ${step + 1} of ${steps.length}`}>{steps.map((name, index) => <li key={name} className={cx('h-0.5 w-10 rounded-full transition-colors duration-(--move)', index <= step ? 'bg-accent' : 'bg-line-strong')} />)}</ol>
        <motion.div key={step} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={MOVE}>
          {at === 'name' && (
            <form onSubmit={(event: SubmitEvent) => { event.preventDefault(); void change({ interface: { name: name.trim() } }).then(next) }}>
              <h1 className="wide text-display font-medium">Your computer, one sentence away</h1>
              <p className="mt-4 max-w-sm text-lead text-pretty text-soft">Say what you need. NEXUS shows its plan, does it, and checks that it worked.</p>
              <div className="mt-8 flex max-w-sm gap-2">
                <input value={name} autoFocus onChange={(event) => setName(event.target.value)} maxLength={40} placeholder="Your name" aria-label="Your name" className={cx(INPUT, 'h-11')} />
                <Button type="submit" tone="main" className="h-11" icon={ArrowRight}>Begin</Button>
              </div>
              <p className="mt-4 text-note text-soft">No account. Everything stays on this computer.</p>
            </form>
          )}
          {at === 'trust' && (
            <>
              <h1 className="wide text-display font-medium">How much may it do without asking?</h1>
              <p className="mt-3 max-w-md text-pretty text-soft">You choose it once, here. NEXUS does not ask again every time, and you can change it in Settings.</p>
              <div className="mt-5 max-w-md"><Trust level={trust} onChange={setTrust} /></div>
              {handy && trust === 'full' && <div className="mt-2 max-w-md border-t border-line"><Switch on={hands} label="Also in other applications" detail="It may press buttons and type in the windows of other programs, and read the screen when you ask." onChange={setHands} /></div>}
              <Always className="mt-4 max-w-md" />
              <div className="mt-6"><Button tone="main" className="h-11" icon={ArrowRight} onClick={() => void change({ trust, trust_chosen: true, ...(handy && trust === 'full' && hands ? { desktop_control: true, vision: true } : {}) }).then(next)}>Continue</Button></div>
            </>
          )}
          {at === 'macOS' && (
            <>
              <h1 className="wide text-display font-medium">What macOS asks you</h1>
              <p className="mt-3 max-w-md text-pretty text-soft">Your Mac asks you before a program may do these. Say yes to what NEXUS shall do for you. All of it can be changed later, in Settings.</p>
              <div className="mt-5 max-w-md border-y border-line"><Allowed /></div>
              <div className="mt-6"><Button tone="main" className="h-11" icon={ArrowRight} onClick={next}>Continue</Button></div>
            </>
          )}
          {at === 'mind' && (
            <>
              <h1 className="wide text-display font-medium">Who thinks?</h1>
              <p className="mt-3 max-w-md text-pretty text-soft">Plain orders, like “open Spotify” or “volume 30”, work at once. With a language model NEXUS also carries out whole tasks by itself: files, commands, the web, questions.</p>
              {pack && (
                <div className="mt-6 flex max-w-md items-center gap-4 border-y border-line py-4">
                  <div className="min-w-0 flex-1">
                    <p className="text-body font-medium">A model on this computer</p>
                    <p className="mt-0.5 text-note text-pretty text-soft">{pack.detail}</p>
                    <p className="mt-1.5 flex items-center gap-1.5 text-note text-soft"><CloudOff size={13} aria-hidden />Nothing leaves this computer.</p>
                    {busy && <div className="mt-2.5 h-1 overflow-hidden rounded-full bg-line" role="status" aria-label="Downloading the model"><div className="h-full origin-left bg-cyan transition-transform" style={{ transform: `scaleX(${total ? done / total : 0})` }} /></div>}
                  </div>
                  {state === 'ready' ? <Check size={18} className="text-cyan" aria-label="Installed" /> : <Button tone="main" icon={Download} disabled={busy} onClick={() => void get(pack)}>{busy ? (state === 'unpacking' ? 'Unpacking' : `${Math.round((done / Math.max(1, total)) * 100)}%`) : `Get it, ${bytes(pack.missing)}`}</Button>}
                </div>
              )}
              <div className="mt-7 flex flex-wrap gap-2">
                <Button tone={state === 'ready' || busy ? 'main' : 'plain'} className="h-11" onClick={end}>{state === 'ready' || busy ? 'Start using NEXUS' : 'Not now'}</Button>
                <Button className="h-11" onClick={() => { end(); open('settings') }}>I have a key for a service</Button>
              </div>
              <p className="mt-4 max-w-md text-note text-pretty text-soft">{busy ? 'The download goes on while you use NEXUS.' : 'You can choose this later, in Settings.'}</p>
            </>
          )}
        </motion.div>
      </div>
    </div>
  )
}
