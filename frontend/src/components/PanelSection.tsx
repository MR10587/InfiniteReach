import type { ReactNode } from 'react'

interface PanelSectionProps {
  title: string
  icon?: ReactNode
  meta?: string
  children: ReactNode
  className?: string
}

export function PanelSection({ title, icon, meta, children, className = '' }: PanelSectionProps) {
  return (
    <section className={`panel-section ${className}`.trim()}>
      <header className="panel-section__header">
        <h2>
          {icon ? <span className="panel-section__icon">{icon}</span> : null}
          {title}
        </h2>
        {meta ? <span className="panel-section__meta">{meta}</span> : null}
      </header>
      <div className="panel-section__body">{children}</div>
    </section>
  )
}
