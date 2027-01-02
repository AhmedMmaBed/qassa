import { Component, type ReactNode } from 'react'
import { Translation } from 'react-i18next'
import { remember } from './errorLog'

/** A page that breaks while drawing says so in its own place; the menu and the help button stay. Going to another page tries again. */
export class CrashGuard extends Component<{ at: string; children: ReactNode }, { broken: boolean }> {
  state = { broken: false }
  static getDerivedStateFromError() { return { broken: true } }
  componentDidCatch() { remember('GET', '/screen', 0, 'screen_broken') }
  componentDidUpdate(was: { at: string }) { if (this.state.broken && was.at !== this.props.at) this.setState({ broken: false }) }
  render() {
    return this.state.broken ? <Translation>{(t) => <div className="notice bad" role="alert">{t('errors.screen_broken')}</div>}</Translation> : this.props.children
  }
}
