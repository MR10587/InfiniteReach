import { useCallback, useEffect, useMemo, useState } from 'react'
import { IncidentPanel } from './components/IncidentPanel'
import { Icon } from './components/Icon'
import { OperationsMap } from './components/OperationsMap'
import { RoadDetailsPanel } from './components/RoadDetailsPanel'
import { RouteComparisonPanel } from './components/RouteComparisonPanel'
import { TopBar } from './components/TopBar'
import { DEFAULT_LAYER_VISIBILITY } from './components/mapTypes'
import type { LayerKey, LayerVisibility } from './components/mapTypes'
import { sampleFloodOverlay } from './data/floodSample'
import { buildInitialScenario, buildRoutingIndex, computeScenario } from './data/routing'
import { useOperationsData } from './hooks/useOperationsData'
import type { ScenarioResult } from './types'

function LoadingScreen() {
  return (
    <div className="status-screen">
      <div className="status-screen__mark">
        <Icon name="crosshair" size={28} />
      </div>
      <h1>Loading operational data</h1>
      <p>Validating generated GeoJSON, route outputs, and dataset configuration.</p>
    </div>
  )
}

function ErrorScreen({ message }: { message: string }) {
  return (
    <div className="status-screen status-screen--error">
      <div className="status-screen__mark">
        <Icon name="alert" size={28} />
      </div>
      <h1>Operational data unavailable</h1>
      <p>{message}</p>
      <p className="status-screen__hint">
        Run the data preparation steps and reload the application.
      </p>
    </div>
  )
}

function isOriginalCoordinate(latitude: number, longitude: number, scenario: ScenarioResult): boolean {
  const incident = scenario.incident
  return (
    Math.abs(latitude - incident.latitude) < 1e-7 &&
    Math.abs(longitude - incident.longitude) < 1e-7
  )
}

export default function App() {
  const state = useOperationsData()
  const [selectedRoadId, setSelectedRoadId] = useState<number | null>(null)
  const [visibility, setVisibility] = useState<LayerVisibility>(DEFAULT_LAYER_VISIBILITY)
  const [leftOpen, setLeftOpen] = useState(false)
  const [rightOpen, setRightOpen] = useState(false)
  const [scenarioOverride, setScenarioOverride] = useState<ScenarioResult | null>(null)
  const [routingError, setRoutingError] = useState<string | null>(null)

  const data = state.status === 'ready' ? state.data : null
  const initialScenario = useMemo(() => (data ? buildInitialScenario(data) : null), [data])
  const routingIndex = useMemo(
    () => (data?.routingGraph ? buildRoutingIndex(data.routingGraph) : null),
    [data],
  )
  const scenario = scenarioOverride ?? initialScenario

  useEffect(() => {
    setScenarioOverride(null)
    setRoutingError(null)
    setSelectedRoadId(null)
  }, [data])

  const handleSelectRoad = useCallback((id: number) => {
    setSelectedRoadId(id)
  }, [])

  const handleLayerChange = useCallback((key: LayerKey, value: boolean) => {
    setVisibility((previous) => ({ ...previous, [key]: value }))
  }, [])

  const handleResetIncident = useCallback(() => {
    setScenarioOverride(null)
    setRoutingError(null)
  }, [])

  const handleIncidentMove = useCallback(
    async (latitude: number, longitude: number) => {
      if (!data || !initialScenario) return
      if (isOriginalCoordinate(latitude, longitude, initialScenario)) {
        handleResetIncident()
        return
      }
      if (!routingIndex) {
        setRoutingError('The exported routing graph is unavailable, so the incident cannot be moved.')
        return
      }

      try {
        const floodValue = await sampleFloodOverlay(data.floodOverlay, latitude, longitude)
        const next = computeScenario({
          data,
          index: routingIndex,
          latitude,
          longitude,
          floodValue,
          floodValueSource: floodValue === null ? 'unavailable' : 'overlay',
          isOriginal: false,
        })
        setScenarioOverride(next)
        setRoutingError(null)
      } catch (error) {
        setRoutingError(
          error instanceof Error ? error.message : 'The incident could not be routed.',
        )
      }
    },
    [data, handleResetIncident, initialScenario, routingIndex],
  )

  if (state.status === 'loading') return <LoadingScreen />
  if (state.status === 'error') return <ErrorScreen message={state.error} />
  if (!data || !scenario) return <LoadingScreen />

  return (
    <div className="app-shell">
      <TopBar
        area={data.manifest.operationalArea ?? 'Blessem, Germany'}
        datasetDateLabel={data.datasetDateLabel}
        datasetStatus={data.manifest.datasetStatus ?? 'Historical simulation'}
        dataSources="OpenStreetMap · flood mask · exported routing graph"
      />

      <div className={`workspace${leftOpen ? ' workspace--left-open' : ''}${rightOpen ? ' workspace--right-open' : ''}`}>
        <aside className="left-panel panel-scroll" aria-label="Incident and dataset information">
          <IncidentPanel
            data={data}
            scenario={scenario}
            routingAvailable={Boolean(data.routingGraph)}
            routingError={routingError}
            onResetIncident={handleResetIncident}
          />
        </aside>

        <main className="map-shell">
          <div className="compact-toolbar">
            <button
              type="button"
              className="compact-toolbar__button"
              onClick={() => setLeftOpen((open) => !open)}
              aria-expanded={leftOpen}
            >
              <Icon name="info" size={15} />
              Scene info
            </button>
            <button
              type="button"
              className="compact-toolbar__button"
              onClick={() => setRightOpen((open) => !open)}
              aria-expanded={rightOpen}
            >
              <Icon name="route" size={15} />
              Compare routes
            </button>
          </div>
          <OperationsMap
            data={data}
            scenario={scenario}
            selectedRoadId={selectedRoadId}
            onSelectRoad={handleSelectRoad}
            visibility={visibility}
            onLayerChange={handleLayerChange}
            onIncidentMove={handleIncidentMove}
            onResetIncident={handleResetIncident}
            routingAvailable={Boolean(data.routingGraph)}
            routingError={routingError}
          />
        </main>

        <aside className="right-panel panel-scroll" aria-label="Route comparison and road details">
          <RouteComparisonPanel
            data={data}
            scenario={scenario}
            onResetIncident={handleResetIncident}
          />
          <RoadDetailsPanel
            data={data}
            selectedRoadId={selectedRoadId}
            onSelectRoad={handleSelectRoad}
          />
        </aside>
      </div>
    </div>
  )
}
