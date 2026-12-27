/** Fewer turns a second than this, and the computer is given a smaller net to draw. */
const ENOUGH = 40
/** In milliseconds: how long it is watched each time, and how long it may take to open before that. */
const OVER = 3000
const OPENING = 1000

/**
 * Watches how often the window gets a turn to draw, and says when that is too seldom. A gap of a quarter of a second
 * is a window that was away or a program that opened: it says nothing about the computer.
 */
export function watch(): (now: number) => boolean {
  let before = 0
  let time = -OPENING
  let turns = 0
  return (now) => {
    const gap = now - before
    before = now
    if (gap >= 250) return false
    time += gap
    if (time <= 0) return false
    turns += 1
    if (time < OVER) return false
    const slow = turns / (time / 1000) < ENOUGH
    time = turns = 0
    return slow
  }
}
