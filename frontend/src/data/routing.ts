import type {
  AppConfig,
  Bounds,
  FloodValueSource,
  GraphEdge,
  GraphNode,
  IncidentState,
  OperationsData,
  Position,
  RouteComparison,
  RouteMetadata,
  RouteRecord,
  RoutingGraphDocument,
  ScenarioResult,
} from '../types'
import { PROJECTED, WGS84, transformPosition } from './crs'

export interface RoutingIndex {
  nodes: Map<number, GraphNode>
  outgoing: Map<number, GraphEdge[]>
  incidentNodes: Set<number>
}

interface HeapItem {
  distance: number
  node: number
}

class MinHeap {
  private items: HeapItem[] = []

  get size(): number {
    return this.items.length
  }

  push(item: HeapItem): void {
    const items = this.items
    items.push(item)
    let index = items.length - 1
    while (index > 0) {
      const parent = (index - 1) >> 1
      if (!this.less(items[index], items[parent])) break
      ;[items[index], items[parent]] = [items[parent], items[index]]
      index = parent
    }
  }

  pop(): HeapItem | undefined {
    const items = this.items
    if (items.length === 0) return undefined
    const top = items[0]
    const last = items.pop() as HeapItem
    if (items.length > 0) {
      items[0] = last
      let index = 0
      for (;;) {
        const left = index * 2 + 1
        const right = left + 1
        let smallest = index
        if (left < items.length && this.less(items[left], items[smallest])) smallest = left
        if (right < items.length && this.less(items[right], items[smallest])) smallest = right
        if (smallest === index) break
        ;[items[index], items[smallest]] = [items[smallest], items[index]]
        index = smallest
      }
    }
    return top
  }

  private less(a: HeapItem, b: HeapItem): boolean {
    return a.distance < b.distance || (a.distance === b.distance && a.node < b.node)
  }
}

export function buildRoutingIndex(graph: RoutingGraphDocument): RoutingIndex {
  const nodes = new Map<number, GraphNode>()
  for (const node of graph.nodes) nodes.set(node.id, node)

  const outgoing = new Map<number, GraphEdge[]>()
  const incidentNodes = new Set<number>()
  for (const edge of graph.edges) {
    incidentNodes.add(edge.u)
    incidentNodes.add(edge.v)
    let list = outgoing.get(edge.u)
    if (!list) {
      list = []
      outgoing.set(edge.u, list)
    }
    list.push(edge)
  }

  return { nodes, outgoing, incidentNodes }
}

export function isInsideBounds(bounds: Bounds, longitude: number, latitude: number): boolean {
  const [[west, south], [east, north]] = bounds
  return longitude >= west && longitude <= east && latitude >= south && latitude <= north
}

function expandBounds(base: Bounds, positions: Position[]): Bounds {
  const result: Bounds = [
    [base[0][0], base[0][1]],
    [base[1][0], base[1][1]],
  ]
  for (const [lon, lat] of positions) {
    result[0][0] = Math.min(result[0][0], lon)
    result[0][1] = Math.min(result[0][1], lat)
    result[1][0] = Math.max(result[1][0], lon)
    result[1][1] = Math.max(result[1][1], lat)
  }
  return result
}

interface SnapResult {
  node: GraphNode
  distanceM: number
}

function snapIncident(
  index: RoutingIndex,
  latitude: number,
  longitude: number,
  maxDistanceM: number,
): SnapResult {
  const [x, y] = transformPosition([longitude, latitude], WGS84, PROJECTED)
  let best: GraphNode | null = null
  let bestDistance = Infinity

  for (const node of index.nodes.values()) {
    if (!index.incidentNodes.has(node.id)) continue
    const distance = Math.hypot(node.x - x, node.y - y)
    if (distance < bestDistance) {
      bestDistance = distance
      best = node
    }
  }

  if (!best) throw new Error('The routing graph has no road nodes to snap to')
  if (bestDistance > maxDistanceM) {
    throw new Error(
      `Incident is ${bestDistance.toFixed(1)} m from the nearest road node; the maximum snap distance is ${maxDistanceM.toFixed(1)} m`,
    )
  }
  return { node: best, distanceM: bestDistance }
}

type PathResult = { nodes: number[]; edges: GraphEdge[] } | null

function shortestPath(
  index: RoutingIndex,
  source: number,
  target: number,
  weight: (edge: GraphEdge) => number,
): PathResult {
  if (source === target) return { nodes: [source], edges: [] }

  const best = new Map<number, number>([[source, 0]])
  const predecessor = new Map<number, { u: number; edge: GraphEdge }>()
  const heap = new MinHeap()
  heap.push({ distance: 0, node: source })

  while (heap.size > 0) {
    const current = heap.pop() as HeapItem
    if (current.distance !== best.get(current.node)) continue
    if (current.node === target) break

    for (const edge of index.outgoing.get(current.node) ?? []) {
      const distance = current.distance + weight(edge)
      const previous = best.get(edge.v)
      if (previous !== undefined && distance >= previous) continue
      best.set(edge.v, distance)
      predecessor.set(edge.v, { u: current.node, edge })
      heap.push({ distance, node: edge.v })
    }
  }

  if (!best.has(target)) return null

  const nodes: number[] = [target]
  const edges: GraphEdge[] = []
  let cursor = target
  while (cursor !== source) {
    const step = predecessor.get(cursor)
    if (!step) return null
    edges.push(step.edge)
    nodes.push(step.u)
    cursor = step.u
  }
  nodes.reverse()
  edges.reverse()
  return { nodes, edges }
}

function round(value: number, digits: number): number {
  const factor = 10 ** digits
  return Math.round(value * factor) / factor
}

interface RouteMetrics {
  coordinates: Position[]
  totalDistanceM: number
  totalFloodExposure: number
  nonzeroFloodEdges: number
  unknownRiskEdges: number
  edgeCount: number
}

function routeMetrics(edges: GraphEdge[]): RouteMetrics {
  const projected: Position[] = []
  let totalDistanceM = 0
  let totalFloodExposure = 0
  let nonzeroFloodEdges = 0
  let unknownRiskEdges = 0

  for (const edge of edges) {
    if (projected.length === 0) {
      projected.push(edge.geometry[0], edge.geometry[1])
    } else {
      projected.push(edge.geometry[1])
    }
    totalDistanceM += edge.lengthM
    totalFloodExposure += edge.lengthM * edge.floodFraction
    if (edge.floodFraction > 0) nonzeroFloodEdges += 1
    if (edge.riskSource === 'fallback') unknownRiskEdges += 1
  }

  return {
    coordinates: projected.map((position) => transformPosition(position, PROJECTED, WGS84)),
    totalDistanceM,
    totalFloodExposure,
    nonzeroFloodEdges,
    unknownRiskEdges,
    edgeCount: edges.length,
  }
}

function buildMetadata(
  label: string,
  config: AppConfig,
  stationMeta: RouteMetadata,
  incident: IncidentState,
  snap: SnapResult,
  metrics: RouteMetrics,
): RouteMetadata {
  return {
    route: label,
    found: true,
    risk_weight: config.defaults.risk_weight,
    unknown_risk_fallback: config.defaults.unknown_risk_fallback,
    max_snap_distance_m: config.defaults.max_snap_distance_m,
    original_start_lat: config.emergency_base.latitude,
    original_start_lon: config.emergency_base.longitude,
    original_end_lat: incident.latitude,
    original_end_lon: incident.longitude,
    start_node: stationMeta.start_node,
    end_node: snap.node.id,
    start_snap_distance_m: stationMeta.start_snap_distance_m,
    end_snap_distance_m: round(snap.distanceM, 3),
    start_snapped_lat: stationMeta.start_snapped_lat,
    start_snapped_lon: stationMeta.start_snapped_lon,
    end_snapped_lat: snap.node.lat,
    end_snapped_lon: snap.node.lon,
    flood_value_at_incident: incident.floodMaskValue ?? -1,
    station_flood_samples_checked: stationMeta.station_flood_samples_checked,
    total_distance_m: round(metrics.totalDistanceM, 3),
    total_flood_exposure: round(metrics.totalFloodExposure, 6),
    nonzero_flood_edges: metrics.nonzeroFloodEdges,
    unknown_risk_edges: metrics.unknownRiskEdges,
    edge_count: metrics.edgeCount,
  }
}

function compareRoutes(shortest: RouteRecord, riskAware: RouteRecord): RouteComparison {
  const shortMeta = shortest.metadata
  const awareMeta = riskAware.metadata
  const distanceDeltaM = awareMeta.total_distance_m - shortMeta.total_distance_m
  const exposureDelta = awareMeta.total_flood_exposure - shortMeta.total_flood_exposure
  return {
    distanceDeltaM,
    distanceDeltaPct: shortMeta.total_distance_m > 0 ? (distanceDeltaM / shortMeta.total_distance_m) * 100 : null,
    exposureDelta,
    exposureReductionPct: shortMeta.total_flood_exposure > 0 ? (-exposureDelta / shortMeta.total_flood_exposure) * 100 : null,
    nonzeroEdgeDelta: awareMeta.nonzero_flood_edges - shortMeta.nonzero_flood_edges,
  }
}

export interface ComputeScenarioInput {
  data: OperationsData
  index: RoutingIndex
  latitude: number
  longitude: number
  floodValue: number | null
  floodValueSource: FloodValueSource
  isOriginal: boolean
}

export function computeScenario({
  data,
  index,
  latitude,
  longitude,
  floodValue,
  floodValueSource,
  isOriginal,
}: ComputeScenarioInput): ScenarioResult {
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
    throw new Error('Incident coordinates must be finite numbers')
  }
  if (!data.routingGraph) throw new Error('Routing graph is not available')

  const rasterBounds = data.routingGraph.metadata.rasterBoundsWgs84
  if (!isInsideBounds(rasterBounds, longitude, latitude)) {
    throw new Error('Incident is outside the historical raster coverage')
  }

  const snap = snapIncident(index, latitude, longitude, data.config.defaults.max_snap_distance_m)
  const incident: IncidentState = {
    latitude,
    longitude,
    snappedLatitude: snap.node.lat,
    snappedLongitude: snap.node.lon,
    snapDistanceM: round(snap.distanceM, 3),
    node: snap.node.id,
    floodMaskValue: floodValue,
    floodValueSource,
    isOriginal,
  }

  const stationMeta = data.routes.shortest.metadata
  const shortestPathResult = shortestPath(index, stationMeta.start_node, snap.node.id, (edge) => edge.lengthM)
  const riskPathResult = shortestPath(index, stationMeta.start_node, snap.node.id, (edge) => edge.cost)
  if (!shortestPathResult || !riskPathResult) {
    throw new Error('No route was found from the station to the selected road node')
  }

  const shortestMetrics = routeMetrics(shortestPathResult.edges)
  const riskMetrics = routeMetrics(riskPathResult.edges)
  const shortest: RouteRecord = {
    label: data.routes.shortest.label,
    metadata: buildMetadata(
      data.routes.shortest.label,
      data.config,
      stationMeta,
      incident,
      snap,
      shortestMetrics,
    ),
    coordinates: shortestMetrics.coordinates,
    crs: WGS84,
  }
  const riskAware: RouteRecord = {
    label: data.routes.riskAware.label,
    metadata: buildMetadata(
      data.routes.riskAware.label,
      data.config,
      stationMeta,
      incident,
      snap,
      riskMetrics,
    ),
    coordinates: riskMetrics.coordinates,
    crs: WGS84,
  }

  const bounds = expandBounds(data.bounds, [
    [longitude, latitude],
    [snap.node.lon, snap.node.lat],
    ...shortest.coordinates,
    ...riskAware.coordinates,
  ])

  return {
    incident,
    routes: { shortest, riskAware },
    comparison: compareRoutes(shortest, riskAware),
    bounds,
    source: 'browser',
  }
}

export function buildInitialScenario(data: OperationsData): ScenarioResult {
  return {
    incident: data.incident,
    routes: data.routes,
    comparison: data.comparison,
    bounds: data.bounds,
    source: 'generated',
  }
}

export function routeBounds(data: OperationsData, scenario: ScenarioResult): Bounds {
  return expandBounds(data.bounds, [
    [scenario.incident.longitude, scenario.incident.latitude],
    [scenario.incident.snappedLongitude, scenario.incident.snappedLatitude],
    ...scenario.routes.shortest.coordinates,
    ...scenario.routes.riskAware.coordinates,
  ])
}
