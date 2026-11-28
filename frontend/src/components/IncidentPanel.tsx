import type { OperationsData, ScenarioResult } from '../types'
import { formatCoordinate, formatDatasetDate, formatMetres } from '../lib/format'
import { DataStatusIndicator } from './DataStatusIndicator'
import { Icon } from './Icon'
import { PanelSection } from './PanelSection'

interface IncidentPanelProps {
  data: OperationsData
  scenario: ScenarioResult
  routingAvailable: boolean
  routingError: string | null
  onResetIncident: () => void
}

function Metric({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="metric">
      <span className="metric__label">{label}</span>
      <span className={`metric__value${mono ? ' metric__value--mono' : ''}`}>{value}</span>
    </div>
  )
}

function floodLabel(value: number | null, source: 'generated' | 'overlay' | 'unavailable'): string {
  if (value === null) return 'Unavailable at this point'
  if (source === 'overlay') return `Overlay class ${value} (approx.)`
  return value === 1 ? 'Class 1 — flooded' : 'Class 0 — no flood'
}

export function IncidentPanel({
  data,
  scenario,
  routingAvailable,
  routingError,
  onResetIncident,
}: IncidentPanelProps) {
  const { station, counts, config } = data
  const { incident } = scenario

  return (
    <div className="panel-stack">
      <PanelSection
        title="Selected incident"
        icon={<Icon name="incident" size={15} />}
        meta={incident.isOriginal ? 'TEST SCENARIO' : 'CLICK-RELOCATED'}
      >
        <div className="callout callout--warning">
          {incident.isOriginal
            ? 'Test incident from the generated routing run. It is not a verified real emergency.'
            : 'Incident moved by map click. Routes were recomputed in the browser from the exported graph; no output files are written.'}
        </div>

        {routingError ? (
          <div className="callout callout--error">
            <strong>Incident not moved.</strong> {routingError}
          </div>
        ) : null}

        {!routingAvailable ? (
          <div className="callout callout--warning">
            The exported routing graph is unavailable. Run `scripts/build_routing_graph.py`,
            re-prepare the data, and reload to enable map-click relocation.
          </div>
        ) : null}

        <div className="metric-list">
          <Metric label="Position" value={formatCoordinate([incident.longitude, incident.latitude])} mono />
          <Metric label="Snapped node" value={String(incident.node)} mono />
          <Metric label="Snap distance" value={formatMetres(incident.snapDistanceM)} />
          <Metric
            label={incident.floodValueSource === 'overlay' ? 'Overlay flood class' : 'Flood mask at point'}
            value={floodLabel(incident.floodMaskValue, incident.floodValueSource)}
          />
          <Metric
            label="Route source"
            value={scenario.source === 'generated' ? 'Generated files' : 'Browser reroute'}
          />
        </div>

        <div className="source-note">
          {incident.floodValueSource === 'generated'
            ? 'Flood class taken from the generated route metadata.'
            : incident.floodValueSource === 'overlay'
              ? 'Approximate class from the nearest cell of the downsampled overlay; it may differ from the exact raster sample.'
              : 'Flood class unavailable for this point; routing still used graph risk data.'}
        </div>

        {!incident.isOriginal ? (
          <div className="incident-actions">
            <button type="button" className="action-button" onClick={onResetIncident}>
              <Icon name="crosshair" size={13} />
              Reset to generated incident
            </button>
          </div>
        ) : null}
      </PanelSection>

      <PanelSection title="Emergency station" icon={<Icon name="station" size={15} />}>
        <div className="station-name">{station.name}</div>
        <div className="station-address">{station.address}</div>
        <div className="metric-list">
          <Metric label="Position" value={formatCoordinate([station.longitude, station.latitude])} mono />
          <Metric
            label="Snapped node"
            value={String(scenario.routes.shortest.metadata.start_node)}
            mono
          />
          <Metric
            label="Snap distance"
            value={formatMetres(scenario.routes.shortest.metadata.start_snap_distance_m)}
          />
        </div>
        <div className="source-note">{station.source}</div>
      </PanelSection>

      <PanelSection title="Dataset" icon={<Icon name="clock" size={15} />} meta="HISTORICAL">
        <div className="metric-list">
          <Metric label="Event date" value={formatDatasetDate(data.datasetDateLabel)} />
          <Metric label="Status" value="Historical simulation" />
          <Metric label="Road features analyzed" value={String(counts.analyzedFeatures)} />
          <Metric
            label="Potentially affected features"
            value={String(counts.affectedFeatures)}
          />
          <Metric
            label="Unique road geometries"
            value={counts.deduplicatedGeometries === null ? '—' : String(counts.deduplicatedGeometries)}
          />
          <Metric
            label="Affected unique geometries"
            value={counts.affectedDeduplicated === null ? '—' : String(counts.affectedDeduplicated)}
          />
          {data.routingGraph ? (
            <Metric
              label="Routing graph"
              value={`${data.routingGraph.metadata.nodeCount} nodes · ${data.routingGraph.metadata.directedEdgeCount} directed`}
            />
          ) : null}
        </div>
        {counts.bufferAffectedFeatures !== null ? (
          <div className="subtle-note">
            Width-buffer analysis: {counts.bufferAffectedFeatures} features /{' '}
            {counts.bufferAffectedDeduplicated ?? '—'} unique geometries potentially affected.
          </div>
        ) : null}
        <div className="subtle-note">
          Feature counts include opposite-direction geometry pairs. Unique geometry counts
          deduplicate those pairs.
        </div>
      </PanelSection>

      <PanelSection title="Data limitations" icon={<Icon name="alert" size={15} />}>
        <ul className="limitation-list">
          <li>Flood fraction is sampled centerline exposure, not confirmed flooded road length.</li>
          <li>A potentially affected road is not evidence of closure or unsafe passage.</li>
          <li>Missing risk data uses a conservative fallback in the routing model.</li>
          <li>
            Routing parameters: weight {config.defaults.risk_weight.toFixed(2)}, fallback{' '}
            {config.defaults.unknown_risk_fallback.toFixed(2)}, max snap{' '}
            {formatMetres(config.defaults.max_snap_distance_m, 0)}.
          </li>
        </ul>
      </PanelSection>

      <DataStatusIndicator manifest={data.manifest} />
    </div>
  )
}
