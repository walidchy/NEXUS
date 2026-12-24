import { Component, type ReactNode } from 'react'
import { Failure } from './ui'

/** A screen that breaks says so and can be opened again. The rest of the window goes on. */
export class Boundary extends Component<{ children: ReactNode; name: string }, { error: Error | null }> {
  override state = { error: null as Error | null }

  static getDerivedStateFromError(error: Error): { error: Error } {
    return { error }
  }

  override componentDidUpdate(before: { name: string }): void {
    if (before.name !== this.props.name && this.state.error) this.setState({ error: null })
  }

  override render(): ReactNode {
    if (!this.state.error) return this.props.children
    return (
      <div className="grid flex-1 place-items-center p-8">
        <Failure message={`This screen stopped: ${this.state.error.message}`} retry={() => this.setState({ error: null })} />
      </div>
    )
  }
}
