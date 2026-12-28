/** In milliseconds: how long the window may take to open before it is watched. */
const OPENING = 1000
/** A gap this long is a window that was away or a program that opened, and says nothing about the computer. */
const AWAY = 250
/** So many of them in a row are neither. They are a computer that draws one picture for that long. */
const TWICE = 2

/**
 * Watches how often the window gets a turn to draw, and says when that is too seldom: fewer turns a second than
 * `enough`, for `over` milliseconds.
 */
export function watch({ enough, over }: { enough: number; over: number }): (now: number) => boolean {
  let before = 0
  let away = 0
  let time = -OPENING
  let turns = 0
  return (now) => {
    const gap = now - before
    before = now
    away = gap >= AWAY ? away + 1 : 0
    if (away && away <= TWICE) return false
    time += gap
    if (time <= 0) return false
    turns += 1
    if (time < over) return false
    const slow = turns / (time / 1000) < enough
    time = turns = 0
    return slow
  }
}
