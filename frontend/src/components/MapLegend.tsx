interface MapLegendProps {
  floodAvailable: boolean
}

const legendItems = [
  { key: 'flood', label: 'Historical flood extent', className: 'legend__swatch--flood' },
  { key: 'roads', label: 'Road network', className: 'legend__swatch--roads' },
  { key: 'affected', label: 'Potentially affected roads', className: 'legend__swatch--affected' },
  { key: 'shortest', label: 'Shortest route', className: 'legend__swatch--shortest' },
  { key: 'riskAware', label: 'Risk-aware route', className: 'legend__swatch--risk' },
  { key: 'station', label: 'Emergency station', className: 'legend__swatch--station' },
  { key: 'incident', label: 'Test incident', className: 'legend__swatch--incident' },
] as const

export function MapLegend({ floodAvailable }: MapLegendProps) {
  return (
    <div className="map-legend" aria-label="Map legend">
      <div className="map-legend__title">Legend</div>
      <div className="map-legend__items">
        {legendItems.map((item) => {
          const unavailable = item.key === 'flood' && !floodAvailable
          return (
            <div
              className={`map-legend__item${unavailable ? ' map-legend__item--muted' : ''}`}
              key={item.key}
            >
              <span className={`legend__swatch ${item.className}`} aria-hidden="true" />
              <span>{item.label}</span>
              {unavailable ? <span className="map-legend__note">unavailable</span> : null}
            </div>
          )
        })}
      </div>
    </div>
  )
}
