import type { RoadFeature, OperationsData } from '../types'
import {
  describeStatus,
  formatFractionAsPercent,
  formatMetres,
  formatRoadName,
  widthSourceLabel,
} from '../lib/format'
import { Icon } from './Icon'
import { PanelSection } from './PanelSection'

interface RoadDetailsPanelProps {
  data: OperationsData
  selectedRoadId: number | null
  onSelectRoad: (id: number) => void
}

function DetailRow({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="detail-row">
      <span className="detail-row__label">{label}</span>
      <span className={`detail-row__value${mono ? ' detail-row__value--mono' : ''}`}>
        {value}
      </span>
    </div>
  )
}

function widthBasis(road: RoadFeature): string {
  if (!dataWidthAvailable(road)) return 'Unknown width'
  if (road.width_is_estimate === true) return 'Estimated'
  if (road.width_source === 'width' || road.width_source === 'width_carriageway') {
    return 'OSM tag (not field-verified)'
  }
  return road.width_is_estimate === false ? 'Tag-based' : 'Unknown width'
}

function dataWidthAvailable(road: RoadFeature): boolean {
  return road.width_source !== undefined && road.width_source !== 'UNKNOWN_WIDTH'
}

export function RoadDetailsPanel({
  data,
  selectedRoadId,
  onSelectRoad,
}: RoadDetailsPanelProps) {
  const selected = selectedRoadId === null ? null : data.roads.find((road) => road.featureId === selectedRoadId) ?? null
  if (!selected) return null

  const topAffected = [...data.affectedRoads]
    .sort((a, b) => b.flooded_fraction - a.flooded_fraction)
    .slice(0, 6)

  return (
    <div className="panel-stack">
      <PanelSection title="Road width" icon={<Icon name="info" size={15} />}>
        {!data.widthAvailable ? (
          <div className="empty-state empty-state--compact">
            <p>Width analysis not available.</p>
            <span>Width-specific fields are hidden until a width analysis file is generated.</span>
          </div>
        ) : (
          <div className="detail-list">
            <DetailRow
              label="Road width"
              value={selected.road_width_m === null || selected.road_width_m === undefined ? '—' : formatMetres(selected.road_width_m)}
            />
            <DetailRow label="Width source" value={widthSourceLabel(selected.width_source)} />
            <DetailRow label="Measurement basis" value={widthBasis(selected)} />
            <DetailRow
              label="Confidence"
              value={
                selected.width_confidence
                  ? selected.width_confidence.replace(/_/g, ' ')
                  : '—'
              }
            />
            <DetailRow
              label="Buffer flood fraction"
              value={
                selected.buffer_flooded_fraction === null ||
                selected.buffer_flooded_fraction === undefined
                  ? 'Not available'
                  : `${formatFractionAsPercent(selected.buffer_flooded_fraction)} (${selected.buffer_flooded_cells ?? 0}/${selected.buffer_total_cells ?? 0} cells)`
              }
            />
            <DetailRow
              label="Buffer status"
              value={
                selected.buffer_flood_status
                  ? describeStatus(selected.buffer_flood_status).label
                  : 'Not available'
              }
            />
          </div>
        )}
        <div className="definition definition--tight">
          <p>
            Widths from lanes or highway class are estimates. Tag-based widths are not
            verified field measurements.
          </p>
        </div>
      </PanelSection>

      <PanelSection title="Nearby affected segments" icon={<Icon name="layers" size={15} />} meta={`${data.affectedRoads.length} TOTAL`}>
        <div className="affected-list">
          {topAffected.map((road) => (
            <button
              type="button"
              key={road.featureId}
              onClick={() => onSelectRoad(road.featureId)}
              className={`affected-list__item${road.featureId === selected.featureId ? ' affected-list__item--active' : ''}`}
            >
              <span className="affected-list__name">{formatRoadName(road.name)}</span>
              <span className="affected-list__value">
                {formatFractionAsPercent(road.flooded_fraction, 0)}
              </span>
            </button>
          ))}
        </div>
      </PanelSection>
    </div>
  )
}
