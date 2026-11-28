import type { RoadFeature, OperationsData } from '../types'
import {
  describeStatus,
  formatFractionAsPercent,
  formatHighway,
  formatMetres,
  formatOsmId,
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
  const status = selected ? describeStatus(selected.flood_status) : null
  const topAffected = [...data.affectedRoads]
    .sort((a, b) => b.flooded_fraction - a.flooded_fraction)
    .slice(0, 6)

  return (
    <div className="panel-stack">
      <PanelSection
        title="Road inspection"
        icon={<Icon name="road" size={15} />}
        meta={selected ? `FEATURE ${selected.featureId + 1}` : 'NO SELECTION'}
      >
        {!selected ? (
          <div className="empty-state">
            <Icon name="crosshair" size={22} />
            <p>Select a road segment on the map to inspect its flood exposure.</p>
          </div>
        ) : (
          <div className="detail-list">
            <DetailRow label="OSM ID" value={formatOsmId(selected.osmid)} mono />
            <DetailRow label="Highway class" value={formatHighway(selected.highway)} />
            <DetailRow label="Road name" value={formatRoadName(selected.name)} />
            <DetailRow label="Road length" value={formatMetres(selected.length)} />
            <DetailRow
              label="Centerline flood fraction"
              value={`${formatFractionAsPercent(selected.flooded_fraction)} (${selected.flooded_samples}/${selected.total_samples} samples)`}
            />
            {status ? (
              <div className="detail-row">
                <span className="detail-row__label">Flood status</span>
                <span className={`status-badge status-badge--${status.tone}`}>
                  {status.label}
                </span>
              </div>
            ) : null}
          </div>
        )}
      </PanelSection>

      {selected ? (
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
      ) : (
        <PanelSection title="Potentially affected" icon={<Icon name="alert" size={15} />} meta={`${data.affectedRoads.length} FEATURES`}>
          {topAffected.length === 0 ? (
            <div className="empty-state empty-state--compact">
              <p>No potentially affected road features in the analysis.</p>
            </div>
          ) : (
            <div className="affected-list">
              {topAffected.map((road) => (
                <button
                  type="button"
                  key={road.featureId}
                  onClick={() => onSelectRoad(road.featureId)}
                  className="affected-list__item"
                >
                  <span className="affected-list__bar">
                    <span style={{ width: `${Math.max(3, road.flooded_fraction * 100)}%` }} />
                  </span>
                  <span className="affected-list__name">{formatRoadName(road.name)}</span>
                  <span className="affected-list__value">
                    {formatFractionAsPercent(road.flooded_fraction, 0)}
                  </span>
                </button>
              ))}
            </div>
          )}
          <div className="subtle-note">
            Showing the six highest sampled centerline fractions. Selection does not imply
            closure or unsafe passage.
          </div>
        </PanelSection>
      )}

      {selected ? (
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
      ) : null}
    </div>
  )
}
