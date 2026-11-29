import { useEffect, useRef } from 'react'
import L from 'leaflet'
import type { Bounds, OperationsData, Position, RoadFeature, ScenarioResult } from '../types'
import { boundsFromPositions } from '../data/crs'
import {
  formatCoordinate,
  formatFractionAsPercent,
  formatHighway,
  formatMetres,
  formatRoadName,
} from '../lib/format'
import { Icon } from './Icon'
import { MapLayerControls } from './MapLayerControls'
import { MapLegend } from './MapLegend'
import type { LayerKey, LayerVisibility } from './mapTypes'

interface OperationsMapProps {
  data: OperationsData
  scenario: ScenarioResult
  selectedRoadId: number | null
  onSelectRoad: (id: number) => void
  visibility: LayerVisibility
  onLayerChange: (key: LayerKey, value: boolean) => void
  onIncidentMove: (latitude: number, longitude: number) => void
  onResetIncident: () => void
  routingAvailable: boolean
  routingError: string | null
}

const ROAD_BASE_STYLE: L.PathOptions = {
  color: '#778694',
  weight: 1.1,
  opacity: 0.42,
}

const AFFECTED_BASE_STYLE: L.PathOptions = {
  color: '#f0523a',
  weight: 2.5,
  opacity: 0.95,
}

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (character) =>
    ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    })[character] ?? character,
  )
}

function lineFeature(coordinates: Position[], properties: Record<string, unknown>) {
  return {
    type: 'Feature' as const,
    geometry: { type: 'LineString' as const, coordinates },
    properties,
  }
}

function roadTooltip(road: RoadFeature): string {
  return [
    `<strong>${escapeHtml(formatRoadName(road.name))}</strong>`,
    `${escapeHtml(formatHighway(road.highway))} · ${escapeHtml(formatMetres(road.length, 0))}`,
    `Centerline exposure ${formatFractionAsPercent(road.flooded_fraction)}`,
  ].join('<br/>')
}

function roadPopup(road: RoadFeature): string {
  return [
    `<strong>${escapeHtml(formatRoadName(road.name))}</strong>`,
    `OSM ID: ${escapeHtml(String(road.osmid))}`,
    `Class: ${escapeHtml(formatHighway(road.highway))}`,
    `Status: ${escapeHtml(road.flood_status.replace(/_/g, ' ').toLowerCase())}`,
    'Click to inspect this segment in the road panel.',
  ].join('<br/>')
}

function findRoadLayer(layer: L.GeoJSON | null, featureId: number): L.Path | null {
  if (!layer) return null
  let match: L.Path | null = null
  layer.eachLayer((child) => {
    if (match || !(child instanceof L.Path)) return
    const feature = (child as L.Path & { feature?: GeoJSON.Feature }).feature
    const properties = feature?.properties as unknown as RoadFeature | undefined
    if (properties?.featureId === featureId) match = child
  })
  return match
}

function leafletBounds(bounds: Bounds): L.LatLngBoundsExpression {
  const [[west, south], [east, north]] = bounds
  return [
    [south, west],
    [north, east],
  ]
}

function unionBounds(a: Bounds, b: Bounds): Bounds {
  return [
    [Math.min(a[0][0], b[0][0]), Math.min(a[0][1], b[0][1])],
    [Math.max(a[1][0], b[1][0]), Math.max(a[1][1], b[1][1])],
  ]
}

function activeScenarioBounds(data: OperationsData, scenario: ScenarioResult): Bounds | null {
  const positions: Position[] = [
    [data.station.longitude, data.station.latitude],
    [scenario.incident.longitude, scenario.incident.latitude],
    [scenario.incident.snappedLongitude, scenario.incident.snappedLatitude],
    ...scenario.routes.shortest.coordinates,
    ...scenario.routes.riskAware.coordinates,
  ]
  return boundsFromPositions(positions)
}

function isFloodScoped(flood: Bounds, active: Bounds): boolean {
  const combined = unionBounds(flood, active)
  const floodWidth = flood[1][0] - flood[0][0]
  const floodHeight = flood[1][1] - flood[0][1]
  const combinedWidth = combined[1][0] - combined[0][0]
  const combinedHeight = combined[1][1] - combined[0][1]
  return combinedWidth <= floodWidth * 1.25 && combinedHeight <= floodHeight * 1.25
}

function focusBounds(data: OperationsData, scenario: ScenarioResult): Bounds {
  const floodFocus = data.floodOverlay?.floodedBounds ?? data.floodOverlay?.bounds
  const active = activeScenarioBounds(data, scenario)
  if (!floodFocus) return active ?? scenario.bounds
  return active ? unionBounds(floodFocus, active) : floodFocus
}

function fitFocus(map: L.Map, data: OperationsData, scenario: ScenarioResult, animated: boolean) {
  const floodFocus = data.floodOverlay?.floodedBounds ?? data.floodOverlay?.bounds
  const active = activeScenarioBounds(data, scenario)
  const baseMinZoom = map.getMinZoom()
  const canZoomToFlood = Boolean(floodFocus && active && isFloodScoped(floodFocus, active))

  if (canZoomToFlood && floodFocus) {
    map.setMinZoom(Math.min(15, map.getBoundsZoom(leafletBounds(floodFocus)) + 1))
  }

  const bounds = leafletBounds(focusBounds(data, scenario))
  if (animated) {
    map.flyToBounds(bounds, { padding: [28, 28], maxZoom: 15, duration: 0.5 })
  } else {
    map.fitBounds(bounds, { padding: [28, 28], maxZoom: 15 })
  }
  map.setMinZoom(baseMinZoom)
}

function markerIcon(kind: 'station' | 'incident', label: string): L.DivIcon {
  return L.divIcon({
    className: `ops-marker ops-marker--${kind}`,
    html: `<span>${escapeHtml(label)}</span>`,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
    tooltipAnchor: [0, -16],
  })
}

export function OperationsMap({
  data,
  scenario,
  selectedRoadId,
  onSelectRoad,
  visibility,
  onLayerChange,
  onIncidentMove,
  onResetIncident,
  routingAvailable,
  routingError,
}: OperationsMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const layerRefs = useRef<Partial<Record<LayerKey, L.Layer | null>>>({})
  const markerGroupRef = useRef<L.LayerGroup | null>(null)
  const roadsLayerRef = useRef<L.GeoJSON | null>(null)
  const affectedLayerRef = useRef<L.GeoJSON | null>(null)
  const selectedRef = useRef<{ layer: L.Path; baseStyle: L.PathOptions } | null>(null)
  const incidentMoveRef = useRef(onIncidentMove)

  useEffect(() => {
    incidentMoveRef.current = onIncidentMove
  }, [onIncidentMove])

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return
    const map = L.map(containerRef.current, {
      zoomControl: false,
      preferCanvas: false,
      worldCopyJump: false,
      maxBoundsViscosity: 1,
    })
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors',
      crossOrigin: true,
    }).addTo(map)
    mapRef.current = map

    const handleClick = (event: L.LeafletMouseEvent) => {
      incidentMoveRef.current(event.latlng.lat, event.latlng.lng)
    }
    map.on('click', handleClick)

    const frame = requestAnimationFrame(() => map.invalidateSize())
    return () => {
      cancelAnimationFrame(frame)
      map.off('click', handleClick)
      map.remove()
      mapRef.current = null
    }
  }, [])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    const coverage = data.floodOverlay?.bounds
    if (!coverage) {
      map.setMaxBounds(null)
      map.setMinZoom(0)
      return
    }

    const leafletCoverage = leafletBounds(coverage)
    map.setMaxBounds(leafletCoverage)
    const updateMinZoom = () => {
      map.setMinZoom(Math.max(0, map.getBoundsZoom(leafletCoverage) - 1))
    }
    updateMinZoom()
    map.on('resize', updateMinZoom)
    return () => {
      map.off('resize', updateMinZoom)
    }
  }, [data.floodOverlay])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    for (const layer of Object.values(layerRefs.current)) {
      if (layer) map.removeLayer(layer)
    }
    if (markerGroupRef.current) map.removeLayer(markerGroupRef.current)
    layerRefs.current = {}
    selectedRef.current = null

    const roadCollection = {
      type: 'FeatureCollection' as const,
      features: data.roads.map((road) =>
        lineFeature(road.coordinates, {
          ...road,
          coordinates: undefined,
        }),
      ),
    }
    const affectedCollection = {
      type: 'FeatureCollection' as const,
      features: data.affectedRoads.map((road) =>
        lineFeature(road.coordinates, {
          ...road,
          coordinates: undefined,
        }),
      ),
    }

    const bindRoad = (feature: GeoJSON.Feature, layer: L.Layer, baseStyle: L.PathOptions) => {
      const road = feature.properties as unknown as RoadFeature
      layer.bindTooltip(roadTooltip(road), {
        sticky: true,
        direction: 'top',
        className: 'road-tooltip',
      })
      layer.bindPopup(roadPopup(road), { className: 'road-popup', maxWidth: 280 })
      layer.on('click', (event: L.LeafletMouseEvent) => {
        L.DomEvent.stopPropagation(event.originalEvent)
        const path = layer as L.Path
        if (selectedRef.current) {
          selectedRef.current.layer.setStyle(selectedRef.current.baseStyle)
        }
        path.setStyle({
          ...baseStyle,
          color: '#ffffff',
          weight: (baseStyle.weight ?? 1) + 2.2,
          opacity: 1,
        })
        selectedRef.current = { layer: path, baseStyle }
        onSelectRoad(road.featureId)
      })
    }

    const roadsLayer = L.geoJSON(roadCollection, {
      style: () => ROAD_BASE_STYLE,
      onEachFeature: (feature, layer) => bindRoad(feature, layer, ROAD_BASE_STYLE),
    })
    const affectedLayer = L.geoJSON(affectedCollection, {
      style: () => AFFECTED_BASE_STYLE,
      onEachFeature: (feature, layer) => bindRoad(feature, layer, AFFECTED_BASE_STYLE),
    })
    roadsLayerRef.current = roadsLayer
    affectedLayerRef.current = affectedLayer
    layerRefs.current.roads = roadsLayer
    layerRefs.current.affected = affectedLayer

    layerRefs.current.flood = data.floodOverlay
      ? L.imageOverlay(data.floodOverlay.url, leafletBounds(data.floodOverlay.bounds), {
          interactive: false,
          className: 'flood-overlay',
        })
      : null

    const shortestLayer = L.geoJSON(
      lineFeature(scenario.routes.shortest.coordinates, {
        route: scenario.routes.shortest.label,
        distance_m: scenario.routes.shortest.metadata.total_distance_m,
        exposure: scenario.routes.shortest.metadata.total_flood_exposure,
      }),
      {
        style: { color: '#f59e0b', weight: 4, opacity: 0.96 },
        onEachFeature: (_feature, layer) => {
          const meta = scenario.routes.shortest.metadata
          layer.bindTooltip(
            `Shortest route · ${formatMetres(meta.total_distance_m, 0)} · exposure ${formatExposureShort(meta.total_flood_exposure)}`,
            { sticky: true, className: 'route-tooltip' },
          )
          layer.on('click', (event: L.LeafletMouseEvent) => {
            L.DomEvent.stopPropagation(event.originalEvent)
          })
        },
      },
    )
    const riskAwareLayer = L.geoJSON(
      lineFeature(scenario.routes.riskAware.coordinates, {
        route: scenario.routes.riskAware.label,
        distance_m: scenario.routes.riskAware.metadata.total_distance_m,
        exposure: scenario.routes.riskAware.metadata.total_flood_exposure,
      }),
      {
        style: { color: '#34d399', weight: 4.4, opacity: 0.96 },
        onEachFeature: (_feature, layer) => {
          const meta = scenario.routes.riskAware.metadata
          layer.bindTooltip(
            `Risk-aware route · ${formatMetres(meta.total_distance_m, 0)} · exposure ${formatExposureShort(meta.total_flood_exposure)}`,
            { sticky: true, className: 'route-tooltip' },
          )
          layer.on('click', (event: L.LeafletMouseEvent) => {
            L.DomEvent.stopPropagation(event.originalEvent)
          })
        },
      },
    )
    layerRefs.current.shortest = shortestLayer
    layerRefs.current.riskAware = riskAwareLayer

    const stationMarker = L.marker(
      [data.station.latitude, data.station.longitude],
      { icon: markerIcon('station', 'S'), keyboard: true },
    )
      .bindTooltip(`Emergency station · ${data.station.name}`, {
        className: 'marker-tooltip',
      })
      .on('click', (event: L.LeafletMouseEvent) => {
        L.DomEvent.stopPropagation(event.originalEvent)
      })

    const incidentLabel = scenario.incident.isOriginal ? 'Test incident' : 'Relocated incident'
    const incidentMarker = L.marker(
      [scenario.incident.latitude, scenario.incident.longitude],
      { icon: markerIcon('incident', '!'), keyboard: true },
    )
      .bindTooltip(
        `${incidentLabel} · ${formatCoordinate([scenario.incident.longitude, scenario.incident.latitude])}`,
        { className: 'marker-tooltip' },
      )
      .on('click', (event: L.LeafletMouseEvent) => {
        L.DomEvent.stopPropagation(event.originalEvent)
      })

    const markerGroup = L.layerGroup([stationMarker, incidentMarker])
    markerGroupRef.current = markerGroup

    fitFocus(map, data, scenario, scenario.source !== 'generated')
    requestAnimationFrame(() => map.invalidateSize())

    return () => {
      for (const layer of Object.values(layerRefs.current)) {
        if (layer) map.removeLayer(layer)
      }
      if (markerGroupRef.current) map.removeLayer(markerGroupRef.current)
      layerRefs.current = {}
      markerGroupRef.current = null
      roadsLayerRef.current = null
      affectedLayerRef.current = null
      selectedRef.current = null
    }
  }, [data, onSelectRoad, scenario])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    for (const [key, layer] of Object.entries(layerRefs.current)) {
      if (!layer) continue
      const effective = key === 'flood' ? visibility.flood && Boolean(data.floodOverlay) : visibility[key as LayerKey]
      if (effective && !map.hasLayer(layer)) map.addLayer(layer)
      if (!effective && map.hasLayer(layer)) map.removeLayer(layer)
    }

    if (markerGroupRef.current && !map.hasLayer(markerGroupRef.current)) {
      map.addLayer(markerGroupRef.current)
    }

    for (const key of ['affected', 'shortest', 'riskAware'] as LayerKey[]) {
      const layer = layerRefs.current[key]
      if (layer && map.hasLayer(layer) && 'bringToFront' in layer) {
        ;(layer as L.Path).bringToFront()
      }
    }
  }, [data.floodOverlay, scenario, visibility])

  useEffect(() => {
    if (selectedRef.current) {
      selectedRef.current.layer.setStyle(selectedRef.current.baseStyle)
      selectedRef.current = null
    }
    if (selectedRoadId === null) return

    const target =
      findRoadLayer(affectedLayerRef.current, selectedRoadId) ??
      findRoadLayer(roadsLayerRef.current, selectedRoadId)
    if (!target) return

    const baseStyle =
      findRoadLayer(affectedLayerRef.current, selectedRoadId) === target
        ? AFFECTED_BASE_STYLE
        : ROAD_BASE_STYLE
    target.setStyle({
      ...baseStyle,
      color: '#ffffff',
      weight: (baseStyle.weight ?? 1) + 2.2,
      opacity: 1,
    })
    selectedRef.current = { layer: target, baseStyle }
  }, [scenario, selectedRoadId])

  const zoomTo = (position: Position, zoom = 16) => {
    mapRef.current?.flyTo([position[1], position[0]], zoom, { duration: 0.6 })
  }

  const fitLabel = data.floodOverlay?.floodedBounds
    ? 'Zoom to flood area'
    : 'Zoom to full dataset'

  return (
    <div className="map-region">
      <div ref={containerRef} className="map-canvas" aria-label="Blessem operations map" />

      <div className="map-controls" aria-label="Map view controls">
        <button type="button" title="Zoom in" aria-label="Zoom in" onClick={() => mapRef.current?.zoomIn()}>
          <Icon name="plus" size={16} />
        </button>
        <button type="button" title="Zoom out" aria-label="Zoom out" onClick={() => mapRef.current?.zoomOut()}>
          <Icon name="minus" size={16} />
        </button>
        <span className="map-controls__divider" />
        <button
          type="button"
          title="Zoom to station"
          aria-label="Zoom to station"
          onClick={() => zoomTo([data.station.longitude, data.station.latitude], 17)}
        >
          <Icon name="station" size={16} />
        </button>
        <button
          type="button"
          title="Zoom to incident"
          aria-label="Zoom to incident"
          onClick={() => zoomTo([scenario.incident.longitude, scenario.incident.latitude], 17)}
        >
          <Icon name="incident" size={16} />
        </button>
        <button
          type="button"
          title={fitLabel}
          aria-label={fitLabel}
          onClick={() => {
            if (mapRef.current) fitFocus(mapRef.current, data, scenario, false)
          }}
        >
          <Icon name="fit" size={16} />
        </button>
      </div>

      <MapLayerControls
        visibility={visibility}
        floodAvailable={Boolean(data.floodOverlay)}
        onChange={onLayerChange}
      />
      <MapLegend floodAvailable={Boolean(data.floodOverlay)} />

      {routingError ? (
        <div className="map-notice map-notice--error" role="alert">
          <Icon name="alert" size={15} />
          <span>{routingError}</span>
        </div>
      ) : !data.floodOverlay ? (
        <div className="map-notice">
          <Icon name="alert" size={15} />
          <span>
            Flood extent unavailable. Run the mask preprocessing script to generate a
            georeferenced overlay.
          </span>
        </div>
      ) : null}

      <div className={`map-click-hint${routingAvailable ? '' : ' map-click-hint--disabled'}`}>
        <Icon name="crosshair" size={13} />
        <span>{routingAvailable ? 'Click map to move incident' : 'Map-click routing unavailable'}</span>
        {routingAvailable && !scenario.incident.isOriginal ? (
          <button type="button" onClick={onResetIncident}>
            Reset
          </button>
        ) : null}
      </div>

      <div className="map-coordinate" aria-hidden="true">
        EPSG:4326 · WGS 84 · {scenario.source === 'generated' ? 'generated' : 'browser reroute'}
      </div>
    </div>
  )
}

function formatExposureShort(value: number): string {
  return value.toFixed(1)
}
