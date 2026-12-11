import { Component, type ErrorInfo, type ReactNode } from 'react'
import { ErrorState } from './States'

interface Props {
  children: ReactNode
}

interface State {
  error: unknown
}

/**
 * Catches a page that fails to render, so the sidebar and top bar stay usable. Give it a `key`
 * that changes with the route: moving to another page then starts with a clean boundary.
 */
export class RouteErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: unknown): State {
    return { error: error ?? new Error('This page failed to load.') }
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error('Page failed to render', error, info.componentStack)
  }

  render() {
    if (this.state.error !== null) {
      return <ErrorState error={this.state.error} onRetry={() => this.setState({ error: null })} />
    }
    return this.props.children
  }
}
