import type { RouteRecord, ScenarioResult } from '../types'
import {
  formatExposure,
  formatKm,
  formatMetres,
  formatSignedCount,
  formatSignedMetres,
} from '../lib/format'
import { Icon } from './Icon'
import { PanelSection } from './PanelSection'

interface RouteComparisonPanelProps {
  scenario: ScenarioResult
}

function RouteRow({
  route,
  tone,
  badge,
}: {
  route: RouteRecord
  tone: 'shortest' | 'risk'
  badge?: string
}) {
  const meta = route.metadata
  return (
    <div className={`route-row route-row--${tone}`}>
      <div className="route-row__head">
        <span className={`route-row__marker route-row__marker--${tone}`} aria-hidden="true" />
        <div>
          <div className="route-row__name">
            {tone === 'shortest' ? 'Shortest route' : 'Risk-aware route'}
          </div>
          <div className="route-row__sub">{route.label}</div>
        </div>
        {badge ? <span className="route-row__badge">{badge}</span> : null}
      </div>
      <div className="route-row__grid">
        <div>
          <span className="route-row__label">Distance</span>
          <span className="route-row__value">{formatKm(meta.total_distance_m)}</span>
        </div>
        <div>
          <span className="route-row__label">Exposure score</span>
          <span className="route-row__value">{formatExposure(meta.total_flood_exposure)}</span>
        </div>
        <div>
          <span className="route-row__label">Nonzero edges</span>
          <span className="route-row__value">{meta.nonzero_flood_edges}</span>
        </div>
        <div>
          <span className="route-row__label">Route edges</span>
          <span className="route-row__value">{meta.edge_count}</span>
        </div>
      </div>
      <div className="route-row__foot">
        {meta.unknown_risk_edges > 0
          ? `${meta.unknown_risk_edges} edges used the unknown-risk fallback`
          : 'All route edges had analysis data'}
      </div>
    </div>
  )
}

export function RouteComparisonPanel({ scenario }: RouteComparisonPanelProps) {
  const { shortest, riskAware } = scenario.routes
  const { comparison } = scenario
  const exposureReduction = comparison.exposureReductionPct
  const exposureVerb =
    exposureReduction !== null && exposureReduction >= 0 ? 'lower' : 'higher'
  const exposureMagnitude =
    exposureReduction === null ? '—' : `${Math.abs(exposureReduction).toFixed(1)}%`
  const distanceDirection =
    comparison.distanceDeltaM > 0
      ? 'longer'
      : comparison.distanceDeltaM < 0
        ? 'shorter'
        : 'the same length'
  const identicalRoutes =
    comparison.distanceDeltaM === 0 && comparison.exposureDelta === 0
  const riskBadge =
    comparison.exposureDelta < 0
      ? 'Preferred'
      : comparison.exposureDelta === 0
        ? 'Tie'
        : 'Higher exposure'

  return (
    <div className="panel-stack">
      <PanelSection
        title="Route comparison"
        icon={<Icon name="route" size={15} />}
        meta={scenario.source === 'generated' ? 'GENERATED' : 'BROWSER REROUTE'}
      >
        <div className="callout callout--info">
          {scenario.source === 'generated'
            ? 'Metrics read directly from the generated routing files.'
            : 'Recomputed in the browser from the exported routing graph. Results are not written back to outputs/.'}
        </div>
        <RouteRow route={shortest} tone="shortest" />
        <RouteRow route={riskAware} tone="risk" badge={riskBadge} />

        <div className="comparison-strip">
          <div>
            <span className="comparison-strip__label">Distance change</span>
            <span className="comparison-strip__value">
              {formatSignedMetres(comparison.distanceDeltaM)}
              {comparison.distanceDeltaPct !== null
                ? ` (${comparison.distanceDeltaPct >= 0 ? '+' : '−'}${Math.abs(comparison.distanceDeltaPct).toFixed(1)}%)`
                : ''}
            </span>
          </div>
          <div>
            <span className="comparison-strip__label">Exposure change</span>
            <span className="comparison-strip__value comparison-strip__value--green">
              {exposureMagnitude} {exposureVerb}
            </span>
          </div>
          <div>
            <span className="comparison-strip__label">Nonzero edges</span>
            <span className="comparison-strip__value">
              {shortest.metadata.nonzero_flood_edges} → {riskAware.metadata.nonzero_flood_edges} (
              {formatSignedCount(comparison.nonzeroEdgeDelta)})
            </span>
          </div>
        </div>
      </PanelSection>

      <PanelSection title="Why this route" icon={<Icon name="info" size={15} />}>
        {identicalRoutes ? (
          <p className="explanation">
            Both routes are identical for this incident under the current graph and routing
            parameters.
          </p>
        ) : (
          <p className="explanation">
            The risk-aware route is {formatMetres(Math.abs(comparison.distanceDeltaM), 0)}{' '}
            {distanceDirection}, reducing sampled flood exposure by {exposureMagnitude} and{' '}
            {comparison.nonzeroEdgeDelta < 0
              ? `removing ${Math.abs(comparison.nonzeroEdgeDelta)} nonzero-exposure edges`
              : comparison.nonzeroEdgeDelta === 0
                ? 'keeping the same nonzero-exposure edge count'
                : `adding ${comparison.nonzeroEdgeDelta} nonzero-exposure edges`}
            . It trades additional distance for lower measured exposure.
          </p>
        )}
        <div className="definition">
          <span className="definition__label">Exposure metric</span>
          <p>
            Length-weighted sampled flood exposure; not a measurement of actual flooded road
            length.
          </p>
        </div>
        <div className="callout callout--warning">
          Historical prototype — not a validated operational navigation system. Neither route
          is confirmed safe, closed, or passable.
        </div>
      </PanelSection>
    </div>
  )
}
