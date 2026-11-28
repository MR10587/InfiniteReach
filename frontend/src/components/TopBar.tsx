import { Icon } from './Icon'

interface TopBarProps {
  area: string
  datasetDateLabel: string
  datasetStatus: string
  dataSources: string
}

export function TopBar({ area, datasetDateLabel, datasetStatus, dataSources }: TopBarProps) {
  return (
    <header className="topbar">
      <div className="topbar__brand">
        <span className="topbar__mark">
          <Icon name="crosshair" size={20} />
        </span>
        <div>
          <div className="topbar__name">INFINITE REACH</div>
          <div className="topbar__subtitle">Flood-aware emergency route analysis</div>
        </div>
      </div>

      <div className="topbar__context">
        <div className="topbar__item">
          <span className="topbar__label">Operational area</span>
          <span className="topbar__value">{area}</span>
        </div>
        <div className="topbar__item">
          <span className="topbar__label">Dataset</span>
          <span className="topbar__value">{datasetDateLabel}</span>
        </div>
        <div className="topbar__item">
          <span className="topbar__label">Status</span>
          <span className="topbar__value topbar__value--status">
            <span className="status-chip__dot" aria-hidden="true" />
            {datasetStatus}
          </span>
        </div>
        <div className="topbar__item topbar__item--source" title={dataSources}>
          <span className="topbar__label">Data source</span>
          <span className="topbar__value">
            <Icon name="database" size={13} />
            {dataSources}
          </span>
        </div>
      </div>
    </header>
  )
}
