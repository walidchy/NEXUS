import { AnimatePresence, motion } from 'motion/react'
import { lazy, Suspense, useEffect, useRef } from 'react'
import { Boundary } from '@/components/Boundary'
import { Rail, TitleBar, Toasts } from '@/components/Frame'
import { Loading } from '@/components/ui'
import { useStill } from '@/lib/motion'
import { shell } from '@/lib/shell'
import { hush, hushVoice, listen, useVoice, voiceAnswer } from '@/lib/voice'
import { Boot, Recovery } from '@/screens/Boot'
import { Center } from '@/screens/Center'
import { Welcome } from '@/screens/Welcome'
import { enterImmersive, followAddress, open, type Screen, showBar, start, stop, stopEverything, useStore } from '@/state/store'

const pages: Record<Exclude<Screen, 'center'>, ReturnType<typeof lazy>> = {
  conversation: lazy(() => import('@/screens/Conversation')),
  machine: lazy(() => import('@/screens/Machine')),
  projects: lazy(() => import('@/screens/Projects')),
  timeline: lazy(() => import('@/screens/Timeline')),
  settings: lazy(() => import('@/screens/Settings')),
}

/** Escape once steps back. Twice within half a second stops everything. */
function useKeys(): void {
  const last = useRef(-Infinity)
  useEffect(() => {
    const press = (event: KeyboardEvent): void => {
      const typing = event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement || event.target instanceof HTMLSelectElement
      if (event.key === 'Escape') {
        const now = performance.now()
        const twice = now - last.current < 500
        if (twice) void stopEverything()
        last.current = twice ? -Infinity : now
        hushVoice()
        if (useVoice.getState().mode === 'push') hush()
        else if (useStore.getState().immersive) enterImmersive(false)
      } else if (event.key.toLowerCase() === 'b' && (event.ctrlKey || event.metaKey) && !event.shiftKey && !event.altKey) {
        event.preventDefault()
        showBar(!useStore.getState().bar)
      } else if (event.key === 'F11') {
        event.preventDefault()
        enterImmersive(!useStore.getState().immersive)
      } else if (event.key.toLowerCase() === 'f' && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
        enterImmersive(!useStore.getState().immersive)
      }
    }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [])
}

/** The wake word needs an open microphone, so it is on only while both switches are on. */
function useWakeWord(): void {
  // A service with a microphone of its own waits for the name itself, window or not.
  const wanted = useStore((state) => Boolean(state.link === 'live' && !state.voice?.native && state.settings?.voice.microphone && state.settings.voice.wake_word && state.voice?.ears))
  const microphone = useStore((state) => state.settings?.voice.microphone)
  const { ear } = useVoice()
  useEffect(() => {
    if (wanted && ear === 'off') {
      const later = setTimeout(() => void listen('wake'), 400)
      return () => clearTimeout(later)
    }
    if (!wanted && useVoice.getState().mode === 'wake') hush()
    return undefined
  }, [wanted, ear])
  useEffect(() => {
    if (microphone === false) hush()
  }, [microphone])
}

export function App() {
  const { link, screen, immersive, bar, firstRun } = useStore((state) => state)
  const still = useStill()
  useKeys()
  useWakeWord()
  useEffect(() => followAddress(), [])
  useEffect(() => {
    void start()
    return stop
  }, [])
  useEffect(() => {
    // Called by voice, the window comes with the page that shows what is heard and said, whatever was open in it.
    const off = shell.on('front', () => open('center'))
    return () => void off.then((end) => end())
  }, [])
  useEffect(() => {
    document.documentElement.dataset['motion'] = still ? 'reduced' : 'full'
  }, [still])
  useEffect(
    () =>
      useStore.subscribe((now, before) => {
        const latest = now.messages.at(-1)
        if (latest && latest !== before.messages.at(-1) && now.messages.length === before.messages.length + 1) voiceAnswer(latest)
      }),
    [],
  )

  const Page = screen === 'center' ? null : pages[screen]
  const live = link === 'live'
  return (
    <div className="flex h-full flex-col">
      {!immersive && <TitleBar />}
      <div className="flex min-h-0 flex-1">
        {live && !immersive && bar && !firstRun && <Rail />}
        <main className="relative min-w-0 flex-1">
          {link === 'starting' ? (
            <Boot />
          ) : !live ? (
            <Recovery />
          ) : firstRun ? (
            <Welcome />
          ) : (
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={screen} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: still ? 0 : 0.16 }} className="flex h-full">
                <Boundary name={screen}>{Page ? <Suspense fallback={<div className="grid flex-1 place-items-center"><Loading what="Opening" /></div>}><Page /></Suspense> : <Center />}</Boundary>
              </motion.div>
            </AnimatePresence>
          )}
        </main>
      </div>
      <Toasts />
    </div>
  )
}
