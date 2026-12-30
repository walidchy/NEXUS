/** One picture in so many is timed. The answer comes a few pictures later, so nothing waits for it. */
const EVERY = 12
/** So many answers tell what a picture costs. The one in the middle counts: a single slow one says nothing. */
const ENOUGH = 7
/** Pictures that wait for their answer. A card that never gives one is not asked again and again. */
const PATIENCE = 4

/** What WebGL calls it, and TypeScript does not know. */
interface Timer { TIME_ELAPSED_EXT: number; GPU_DISJOINT_EXT: number }

/** How long the graphics card works on one picture of the core, in milliseconds, as it says itself. */
export class Cost {
  /** What the last core of this window cost, for whoever looks at how the program does. */
  static last: number | null = null

  private readonly timer: Timer | null
  private readonly asked: WebGLQuery[] = []
  private readonly took: number[] = []
  private pictures = 0

  constructor(private readonly gl: WebGL2RenderingContext) {
    this.timer = gl.getExtension('EXT_disjoint_timer_query_webgl2') as Timer | null
  }

  /** Draws a picture, and takes the time of some of them. */
  of(draw: () => void): void {
    this.pictures += 1
    const query = this.timer && this.pictures % EVERY === 0 && this.asked.length < PATIENCE ? this.gl.createQuery() : null
    if (!this.timer || !query) return draw()
    this.gl.beginQuery(this.timer.TIME_ELAPSED_EXT, query)
    try {
      draw()
    } finally {
      this.gl.endQuery(this.timer.TIME_ELAPSED_EXT)
      this.asked.push(query)
      this.read()
    }
  }

  private read(): void {
    const { gl, timer } = this
    // The card changed its clock or went to sleep in between: nothing that was measured then is worth anything.
    if (timer && gl.getParameter(timer.GPU_DISJOINT_EXT)) this.forget()
    for (let query = this.asked[0]; query && gl.getQueryParameter(query, gl.QUERY_RESULT_AVAILABLE); query = this.asked[0]) {
      this.took.push(Number(gl.getQueryParameter(query, gl.QUERY_RESULT)) / 1e6)
      gl.deleteQuery(query)
      this.asked.shift()
    }
    this.took.splice(0, this.took.length - ENOUGH)
    Cost.last = this.each ?? Cost.last
  }

  /** What was measured belongs to a picture of another size. */
  forget(): void {
    for (const query of this.asked.splice(0)) this.gl.deleteQuery(query)
    this.took.length = 0
  }

  /** Milliseconds for one picture. Nothing, as long as that is not known. */
  get each(): number | null {
    return this.took.length < ENOUGH ? null : ([...this.took].sort((one, other) => one - other)[ENOUGH >> 1] ?? null)
  }
}
