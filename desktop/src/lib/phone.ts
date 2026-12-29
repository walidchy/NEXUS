import type { PhoneMay } from '@/lib/types'

/** What a phone may be allowed besides watching, and what each of it means. The later ones stand on the first. */
export const MAY: { what: PhoneMay; label: string; detail: string }[] = [
  { what: 'order', label: 'give orders', detail: 'It writes to NEXUS as you do here, stops what runs, and says yes to what can be taken back. Anything else still needs a yes at this computer.' },
  { what: 'power', label: 'switch this computer off', detail: 'It puts it to sleep, restarts it or shuts it down after a second touch on the phone. What is not saved in a program is lost then.' },
  { what: 'files', label: 'exchange files', detail: 'What it sends lands in Downloads, in a folder called NEXUS. It gets only a file that you ask NEXUS to give it, and cannot look for others.' },
]

/** “give orders, switch this computer off, and exchange files”. Empty for a phone that may only watch. */
export const allowed = (may: readonly unknown[]): string => new Intl.ListFormat('en').format(MAY.filter(({ what }) => may.includes(what)).map(({ label }) => label))
