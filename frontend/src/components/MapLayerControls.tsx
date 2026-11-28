import type { LayerKey, LayerVisibility } from './mapTypes'
import { Icon } from './Icon'

interface MapLayerControlsProps {
  visibility: LayerVisibility
  floodAvailable: boolean
  onChange: (key: LayerKey, value: boolean) => void
}

interface ControlItem {
  key: LayerKey
  label: string
  swatchClass: string
}

const controls: ControlItem[] = [
  { key: 'flood', label: 'Flood extent', swatchClass: 'legend__swatch--flood' },
  { key: 'roads', label: 'Road network', swatchClass: 'legend__swatch--roads' },
  { key: 'affected', label: 'Potentially affected roads', swatchClass: 'legend__swatch--affected' },
  { key: 'shortest', label: 'Shortest route', swatchClass: 'legend__swatch--shortest' },
  { key: 'riskAware', label: 'Risk-aware route', swatchClass: 'legend__swatch--risk' },
]

export function MapLayerControls({
  visibility,
  floodAvailable,
  onChange,
}: MapLayerControlsProps) {
  return (
    <div className="layer-controls">
      <div className="layer-controls__header">
        <Icon name="layers" size={15} />
        <span>Layers</span>
      </div>
      <div className="layer-controls__items">
        {controls.map((item) => {
          const disabled = item.key === 'flood' && !floodAvailable
          const checked = visibility[item.key] && !disabled
          return (
            <button
              type="button"
              key={item.key}
              className={`layer-toggle${checked ? ' layer-toggle--on' : ''}`}
              role="switch"
              aria-checked={checked}
              aria-label={item.label}
              disabled={disabled}
              title={disabled ? 'Flood overlay requires preprocessing' : item.label}
              onClick={() => onChange(item.key, !visibility[item.key])}
            >
              <span className={`legend__swatch ${item.swatchClass}`} aria-hidden="true" />
              <span className="layer-toggle__label">{item.label}</span>
              <span className="layer-toggle__track" aria-hidden="true">
                <span className="layer-toggle__thumb" />
              </span>
            </button>
          )
        })}
      </div>
      {!floodAvailable ? (
        <p className="layer-controls__note">
          Flood extent unavailable. Derive a georeferenced PNG from the mask with
          <code> scripts/build_flood_overlay.py</code>.
        </p>
      ) : null}
    </div>
  )
}
