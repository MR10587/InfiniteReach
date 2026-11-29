import type {
  AppConfig,
  Bounds,
  DataCounts,
  DatasetManifest,
  EmergencyBase,
  FloodOverlay,
  GraphEdge,
  GraphNode,
  OperationsData,
  Position,
  RoadFeature,
  RouteComparison,
  RouteMetadata,
  RouteRecord,
  RoutingGraphDocument,
  WidthComparison,
  WidthProperties,
} from '../types'
import {
  PROJECTED,
  WGS84,
  boundsFromPositions,
  crsFromDocument,
  isFinitePosition,
  isWgs84Bounds,
  transformLine,
} from './crs'
import {
  firstNumber,
  isRecord,
  optionalNumber,
  optionalString,
  requireNumber,
  requireRecord,
  requireString,
} from './validate'

function assetUrl(fileName: string): string {
  const base = import.meta.env.BASE_URL || '/'
  const normalized = base.endsWith('/') ? base : `${base}/`
  return `${normalized}data/${fileName}`
}

async function fetchJson<T>(
  fileName: string,
  signal: AbortSignal,
  required: boolean,
): Promise<T | null> {
  const response = await fetch(assetUrl(fileName), { signal })
  if (response.status === 404 && !required) return null
  if (!response.ok) {
    throw new Error(`${fileName} could not be loaded (HTTP ${response.status})`)
  }

  const text = await response.text()
  try {
    return JSON.parse(text) as T
  } catch {
    if (!required) return null
    throw new Error(`${fileName} is not valid JSON`)
  }
}

function requireArray(value: unknown, label: string): unknown[] {
  if (!Array.isArray(value)) throw new Error(`${label} must be an array`)
  return value
}

function parseLineCoordinates(
  feature: Record<string, unknown>,
  crs: string,
  label: string,
): Position[] {
  const geometry = requireRecord(feature.geometry, `${label}.geometry`)
  if (geometry.type !== 'LineString') {
    throw new Error(`${label}.geometry must be a LineString`)
  }
  const rawCoordinates = requireArray(geometry.coordinates, `${label}.geometry.coordinates`)
  const sourcePositions = rawCoordinates.map((value, index) => {
    if (!isFinitePosition(value)) {
      throw new Error(`${label} coordinate ${index} is not a finite [x, y] pair`)
    }
    return [value[0], value[1]] as Position
  })
  const positions = transformLine(sourcePositions, crs)
  const lineBounds = boundsFromPositions(positions)
  if (!lineBounds || !isWgs84Bounds(lineBounds)) {
    throw new Error(`${label} transformed coordinates are not plausible WGS84 values`)
  }
  return positions
}

function parseConfig(document: unknown): AppConfig {
  const root = requireRecord(document, 'config.json')
  const base = requireRecord(root.emergency_base, 'config.emergency_base')
  const defaults = requireRecord(root.defaults, 'config.defaults')

  const emergencyBase: EmergencyBase = {
    name: requireString(base, 'name', 'config.emergency_base'),
    address: requireString(base, 'address', 'config.emergency_base'),
    latitude: requireNumber(base, 'latitude', 'config.emergency_base'),
    longitude: requireNumber(base, 'longitude', 'config.emergency_base'),
    source: requireString(base, 'source', 'config.emergency_base'),
    osm_type: optionalString(base.osm_type) ?? undefined,
    osm_id: optionalNumber(base, 'osm_id') ?? undefined,
    geocoded_at: optionalString(base.geocoded_at) ?? undefined,
    verification_notes: optionalString(base.verification_notes) ?? undefined,
    verified: base.verified === true,
  }

  return {
    emergency_base: emergencyBase,
    defaults: {
      risk_weight: requireNumber(defaults, 'risk_weight', 'config.defaults'),
      unknown_risk_fallback: requireNumber(
        defaults,
        'unknown_risk_fallback',
        'config.defaults',
      ),
      max_snap_distance_m: requireNumber(defaults, 'max_snap_distance_m', 'config.defaults'),
    },
  }
}

function parseOsmId(value: unknown, label: string): number | number[] {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (Array.isArray(value) && value.length > 0) {
    return value.map((item, index) => {
      if (typeof item !== 'number' || !Number.isFinite(item)) {
        throw new Error(`${label}.osmid[${index}] must be a finite number`)
      }
      return item
    })
  }
  throw new Error(`${label}.osmid must be a number or non-empty number array`)
}

function featureKey(osmid: number | number[], length: number, coordinates: Position[]): string {
  const id = Array.isArray(osmid) ? osmid.join('-') : String(osmid)
  const first = coordinates[0]
  const last = coordinates[coordinates.length - 1]
  const round = (value: number) => value.toFixed(3)
  const pair = (position: Position) => `${round(position[0])},${round(position[1])}`
  return `${id}|${round(length)}|${pair(first)}|${pair(last)}`
}

function pickWidthProperties(value: unknown): WidthProperties | null {
  if (!isRecord(value)) return null
  const keys: Array<keyof WidthProperties> = [
    'road_width_m',
    'width_source',
    'width_is_estimate',
    'width_confidence',
    'width_parse_reason',
    'width_fallback_table_version',
    'buffer_flooded_cells',
    'buffer_total_cells',
    'buffer_flooded_fraction',
    'buffer_flood_status',
  ]
  const result: Record<string, unknown> = {}
  for (const key of keys) {
    if (value[key] !== undefined) result[key] = value[key]
  }
  return Object.keys(result).length > 0 ? (result as WidthProperties) : null
}

function parseRoads(
  document: unknown,
  widthDocument: unknown,
): { roads: RoadFeature[]; widthAvailable: boolean } {
  const root = requireRecord(document, 'roads_analysis.geojson')
  const features = requireArray(root.features, 'roads_analysis.features')
  const crs = crsFromDocument(root, PROJECTED)

  const widthMap = new Map<string, WidthProperties>()
  let widthAvailable = false
  if (isRecord(widthDocument) && Array.isArray(widthDocument.features)) {
    widthAvailable = true
    const widthCrs = crsFromDocument(widthDocument, PROJECTED)
    for (const [index, rawFeature] of widthDocument.features.entries()) {
      const feature = requireRecord(rawFeature, `width feature ${index}`)
      const properties = requireRecord(feature.properties, `width feature ${index}.properties`)
      const coordinates = parseLineCoordinates(
        feature,
        widthCrs,
        `width feature ${index}`,
      )
      const width = pickWidthProperties(properties)
      if (!width) continue

      const osmid = properties.osmid
      if (typeof osmid !== 'number' && !Array.isArray(osmid)) continue
      const length = firstNumber(properties.length) ?? 0
      const projectedKeySource = feature.geometry
      const projectedCoordinates = isRecord(projectedKeySource)
        ? requireArray(projectedKeySource.coordinates, `width feature ${index} geometry`)
        : []
      const sourcePositions = projectedCoordinates.filter(isFinitePosition) as Position[]
      widthMap.set(featureKey(osmid, length, sourcePositions.length ? sourcePositions : coordinates), width)
    }
  }

  const roads = features.map((rawFeature, index) => {
    const label = `road feature ${index}`
    const feature = requireRecord(rawFeature, label)
    const properties = requireRecord(feature.properties, `${label}.properties`)
    const coordinates = parseLineCoordinates(feature, crs, label)
    const osmid = parseOsmId(properties.osmid, label)
    const length = requireNumber(properties, 'length', label)
    const floodedSamples = requireNumber(properties, 'flooded_samples', label)
    const totalSamples = requireNumber(properties, 'total_samples', label)
    const floodedFraction = requireNumber(properties, 'flooded_fraction', label)
    const status = requireString(properties, 'flood_status', label)
    const geometry = requireRecord(feature.geometry, `${label}.geometry`)
    const rawCoordinates = requireArray(geometry.coordinates, `${label}.geometry.coordinates`)
      .filter(isFinitePosition) as Position[]
    const key = featureKey(osmid, length, rawCoordinates.length > 0 ? rawCoordinates : coordinates)
    const width = widthAvailable ? widthMap.get(key) ?? null : null

    const road: RoadFeature = {
      featureId: index,
      coordinates,
      osmid,
      highway: (properties.highway as string | string[]) ?? 'unclassified',
      name: optionalString(properties.name),
      ref: optionalString(properties.ref),
      length,
      flooded_samples: floodedSamples,
      total_samples: totalSamples,
      flooded_fraction: floodedFraction,
      flood_status: status,
      sample_interval_m: optionalNumber(properties, 'sample_interval_m') ?? undefined,
    }

    if (width) Object.assign(road, width)
    return road
  })

  return { roads, widthAvailable }
}

function parseRoute(document: unknown, expectedLabel: string): RouteRecord {
  const root = requireRecord(document, `${expectedLabel} route`)
  const features = requireArray(root.features, `${expectedLabel} route.features`)
  if (features.length === 0) {
    throw new Error(`${expectedLabel} route has no geometry`)
  }

  const metadataRecord = isRecord(root.metadata)
    ? root.metadata
    : requireRecord(features[0], `${expectedLabel} route feature`)
  const feature = requireRecord(features[0], `${expectedLabel} route feature`)
  const crs = crsFromDocument(root, WGS84)
  const coordinates = parseLineCoordinates(feature, crs, `${expectedLabel} route`)
  const prefix = `${expectedLabel} route metadata`

  const metadata: RouteMetadata = {
    route: requireString(metadataRecord, 'route', prefix),
    found: metadataRecord.found === true,
    risk_weight: requireNumber(metadataRecord, 'risk_weight', prefix),
    unknown_risk_fallback: requireNumber(metadataRecord, 'unknown_risk_fallback', prefix),
    max_snap_distance_m: requireNumber(metadataRecord, 'max_snap_distance_m', prefix),
    original_start_lat: requireNumber(metadataRecord, 'original_start_lat', prefix),
    original_start_lon: requireNumber(metadataRecord, 'original_start_lon', prefix),
    original_end_lat: requireNumber(metadataRecord, 'original_end_lat', prefix),
    original_end_lon: requireNumber(metadataRecord, 'original_end_lon', prefix),
    start_node: requireNumber(metadataRecord, 'start_node', prefix),
    end_node: requireNumber(metadataRecord, 'end_node', prefix),
    start_snap_distance_m: requireNumber(metadataRecord, 'start_snap_distance_m', prefix),
    end_snap_distance_m: requireNumber(metadataRecord, 'end_snap_distance_m', prefix),
    start_snapped_lat: requireNumber(metadataRecord, 'start_snapped_lat', prefix),
    start_snapped_lon: requireNumber(metadataRecord, 'start_snapped_lon', prefix),
    end_snapped_lat: requireNumber(metadataRecord, 'end_snapped_lat', prefix),
    end_snapped_lon: requireNumber(metadataRecord, 'end_snapped_lon', prefix),
    flood_value_at_incident: requireNumber(metadataRecord, 'flood_value_at_incident', prefix),
    station_flood_samples_checked: requireNumber(
      metadataRecord,
      'station_flood_samples_checked',
      prefix,
    ),
    total_distance_m: requireNumber(metadataRecord, 'total_distance_m', prefix),
    total_flood_exposure: requireNumber(metadataRecord, 'total_flood_exposure', prefix),
    nonzero_flood_edges: requireNumber(metadataRecord, 'nonzero_flood_edges', prefix),
    unknown_risk_edges: requireNumber(metadataRecord, 'unknown_risk_edges', prefix),
    edge_count: requireNumber(metadataRecord, 'edge_count', prefix),
  }

  if (!metadata.found) throw new Error(`${expectedLabel} route reports found=false`)

  return { label: metadata.route, metadata, coordinates, crs }
}

function buildComparison(shortest: RouteRecord, riskAware: RouteRecord): RouteComparison {
  const shortMeta = shortest.metadata
  const awareMeta = riskAware.metadata
  const distanceDeltaM = awareMeta.total_distance_m - shortMeta.total_distance_m
  const exposureDelta = awareMeta.total_flood_exposure - shortMeta.total_flood_exposure

  return {
    distanceDeltaM,
    distanceDeltaPct:
      shortMeta.total_distance_m > 0
        ? (distanceDeltaM / shortMeta.total_distance_m) * 100
        : null,
    exposureDelta,
    exposureReductionPct:
      shortMeta.total_flood_exposure > 0
        ? (-exposureDelta / shortMeta.total_flood_exposure) * 100
        : null,
    nonzeroEdgeDelta: awareMeta.nonzero_flood_edges - shortMeta.nonzero_flood_edges,
  }
}

function undirectedKey(coordinates: Position[]): string {
  const encode = (positions: Position[]) =>
    positions.map(([x, y]) => `${x.toFixed(5)},${y.toFixed(5)}`).join(';')
  const forward = encode(coordinates)
  const reverse = encode([...coordinates].reverse())
  return forward <= reverse ? forward : reverse
}

function buildCounts(
  roads: RoadFeature[],
  widthComparison: WidthComparison | null,
): DataCounts {
  const affected = roads.filter((road) => road.flood_status === 'POTENTIALLY_AFFECTED')
  const bufferAffected = roads.filter(
    (road) => road.buffer_flood_status === 'POTENTIALLY_AFFECTED',
  )
  const deduplicated = new Set(roads.map((road) => undirectedKey(road.coordinates)))
  const affectedDeduplicated = new Set(affected.map((road) => undirectedKey(road.coordinates)))

  return {
    analyzedFeatures: roads.length,
    affectedFeatures: affected.length,
    deduplicatedGeometries:
      widthComparison?.deduplicated_geometry_level?.centerline_geometries ??
      deduplicated.size,
    affectedDeduplicated:
      widthComparison?.deduplicated_geometry_level?.centerline_potentially_affected ??
      affectedDeduplicated.size,
    bufferAffectedFeatures:
      widthComparison?.feature_level?.buffer_potentially_affected ??
      (roads.some((road) => road.buffer_flood_status !== undefined)
        ? bufferAffected.length
        : null),
    bufferAffectedDeduplicated:
      widthComparison?.deduplicated_geometry_level?.buffer_potentially_affected ?? null,
  }
}

function parseWgs84Bounds(value: unknown): Bounds | null {
  if (!Array.isArray(value) || value.length !== 2 || !value.every(isFinitePosition)) {
    return null
  }
  const bounds: Bounds = [
    [value[0][0], value[0][1]],
    [value[1][0], value[1][1]],
  ]
  return isWgs84Bounds(bounds) ? bounds : null
}

function parseFloodOverlay(manifest: DatasetManifest, document: unknown): FloodOverlay | null {
  if (manifest.floodOverlayAvailable !== true || !isRecord(document)) return null
  const bounds = parseWgs84Bounds(document.bounds)
  if (!bounds) return null

  const rawSize = document.overlay_size_px
  const overlaySizePx: [number, number] =
    Array.isArray(rawSize) && rawSize.length === 2 && rawSize.every(Number.isFinite)
      ? [rawSize[0] as number, rawSize[1] as number]
      : [0, 0]

  return {
    url: assetUrl('flood_mask_overlay.png'),
    bounds,
    floodedBounds: parseWgs84Bounds(document.flooded_bounds),
    overlaySizePx,
    note: optionalString(document.note) ?? undefined,
  }
}

function finiteNumber(value: unknown, label: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new Error(`${label} must be a finite number`)
  }
  return value
}

function parseRoutingGraph(document: unknown, config: AppConfig): RoutingGraphDocument {
  const root = requireRecord(document, 'routing_graph.json')
  if (root.type !== 'RoutingGraph') {
    throw new Error('routing_graph.json has the wrong type')
  }
  if (root.projectedCrs !== PROJECTED || root.wgs84Crs !== WGS84) {
    throw new Error('routing_graph.json declares unsupported coordinate systems')
  }
  const metadataRecord = requireRecord(root.metadata, 'routing_graph.metadata')
  const rawBounds = metadataRecord.rasterBoundsWgs84
  if (
    !Array.isArray(rawBounds) ||
    rawBounds.length !== 2 ||
    !rawBounds.every(isFinitePosition)
  ) {
    throw new Error('routing_graph.metadata.rasterBoundsWgs84 must be a WGS84 bounds pair')
  }
  const rasterBoundsWgs84: Bounds = [
    [rawBounds[0][0], rawBounds[0][1]],
    [rawBounds[1][0], rawBounds[1][1]],
  ]
  if (!isWgs84Bounds(rasterBoundsWgs84)) {
    throw new Error('routing_graph.metadata.rasterBoundsWgs84 is not plausible WGS84')
  }

  const riskWeight = finiteNumber(metadataRecord.riskWeight, 'routing_graph.metadata.riskWeight')
  const unknownRiskFallback = finiteNumber(
    metadataRecord.unknownRiskFallback,
    'routing_graph.metadata.unknownRiskFallback',
  )
  const maxSnapDistanceM = finiteNumber(
    metadataRecord.maxSnapDistanceM,
    'routing_graph.metadata.maxSnapDistanceM',
  )
  if (
    riskWeight !== config.defaults.risk_weight ||
    unknownRiskFallback !== config.defaults.unknown_risk_fallback ||
    maxSnapDistanceM !== config.defaults.max_snap_distance_m
  ) {
    throw new Error('routing graph parameters do not match config.json; regenerate the graph')
  }

  const rawNodes = requireArray(root.nodes, 'routing_graph.nodes')
  const nodes: GraphNode[] = rawNodes.map((value, index) => {
    const label = `routing_graph.nodes[${index}]`
    const record = requireRecord(value, label)
    return {
      id: finiteNumber(record.id, `${label}.id`),
      x: finiteNumber(record.x, `${label}.x`),
      y: finiteNumber(record.y, `${label}.y`),
      lon: finiteNumber(record.lon, `${label}.lon`),
      lat: finiteNumber(record.lat, `${label}.lat`),
    }
  })
  const nodeIds = new Set(nodes.map((node) => node.id))
  if (nodeIds.size !== nodes.length) throw new Error('routing graph contains duplicate node IDs')

  const rawEdges = requireArray(root.edges, 'routing_graph.edges')
  const edges: GraphEdge[] = rawEdges.map((value, index) => {
    const label = `routing_graph.edges[${index}]`
    const record = requireRecord(value, label)
    const rawKey = requireArray(record.key, `${label}.key`)
    if (rawKey.length !== 3) throw new Error(`${label}.key must contain three values`)
    if (typeof rawKey[1] !== 'string' || rawKey[1].trim() === '') {
      throw new Error(`${label}.key[1] must be a direction string`)
    }
    const rawGeometry = requireArray(record.geometry, `${label}.geometry`)
    if (rawGeometry.length !== 2 || !rawGeometry.every(isFinitePosition)) {
      throw new Error(`${label}.geometry must contain two finite [x, y] points`)
    }
    const floodFraction = finiteNumber(record.floodFraction, `${label}.floodFraction`)
    if (floodFraction < 0 || floodFraction > 1) {
      throw new Error(`${label}.floodFraction must be between 0 and 1`)
    }
    const edge: GraphEdge = {
      u: finiteNumber(record.u, `${label}.u`),
      v: finiteNumber(record.v, `${label}.v`),
      key: [
        finiteNumber(rawKey[0], `${label}.key[0]`),
        rawKey[1],
        finiteNumber(rawKey[2], `${label}.key[2]`),
      ],
      wayId: finiteNumber(record.wayId, `${label}.wayId`),
      geometry: [rawGeometry[0], rawGeometry[1]],
      lengthM: finiteNumber(record.lengthM, `${label}.lengthM`),
      floodFraction,
      riskSource: requireString(record, 'riskSource', label),
      cost: finiteNumber(record.cost, `${label}.cost`),
    }
    if (edge.lengthM <= 0) throw new Error(`${label}.lengthM must be positive`)
    if (!nodeIds.has(edge.u) || !nodeIds.has(edge.v)) {
      throw new Error(`${label} references a missing graph node`)
    }
    return edge
  })

  return {
    type: 'RoutingGraph',
    projectedCrs: requireString(root, 'projectedCrs', 'routing_graph'),
    wgs84Crs: requireString(root, 'wgs84Crs', 'routing_graph'),
    metadata: {
      riskWeight,
      unknownRiskFallback,
      maxSnapDistanceM,
      nodeCount: nodes.length,
      directedEdgeCount: edges.length,
      rasterBoundsWgs84,
      sources: Array.isArray(metadataRecord.sources)
        ? metadataRecord.sources.filter((item): item is string => typeof item === 'string')
        : undefined,
      note: optionalString(metadataRecord.note) ?? undefined,
    },
    nodes,
    edges,
  }
}

function datasetDateLabel(manifest: DatasetManifest): string {
  const iso =
    manifest.datasetDate ??
    manifest.rasterSource?.match(/_(\d{4})(\d{2})(\d{2})_/ )?.slice(1).join('-') ??
    null
  if (!iso) return 'Date unavailable'
  const [year, month, day] = iso.split('-').map(Number)
  if (!year || !month || !day) return iso
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  })
}

export async function loadOperationsData(signal: AbortSignal): Promise<OperationsData> {
  const [manifest, config, roadsDocument, widthDocument, widthComparison, shortestDocument, riskAwareDocument, routingGraphDocument, overlayBounds] =
    await Promise.all([
      fetchJson<DatasetManifest>('dataset_manifest.json', signal, true),
      fetchJson<unknown>('config.json', signal, true),
      fetchJson<unknown>('roads_analysis.geojson', signal, true),
      fetchJson<unknown>('roads_width_analysis.geojson', signal, false),
      fetchJson<WidthComparison>('width_comparison.json', signal, false),
      fetchJson<unknown>('shortest_route.geojson', signal, true),
      fetchJson<unknown>('risk_aware_route.geojson', signal, true),
      fetchJson<unknown>('routing_graph.json', signal, true),
      fetchJson<unknown>('flood_mask_bounds.json', signal, false),
    ])

  if (!manifest) throw new Error('dataset_manifest.json could not be loaded')
  if (!config) throw new Error('config.json could not be loaded')
  if (!roadsDocument) throw new Error('roads_analysis.geojson could not be loaded')
  if (!shortestDocument || !riskAwareDocument) {
    throw new Error('route GeoJSON could not be loaded')
  }
  if (!routingGraphDocument) {
    throw new Error('routing_graph.json could not be loaded')
  }

  const parsedConfig = parseConfig(config)
  const routingGraph = parseRoutingGraph(routingGraphDocument, parsedConfig)
  const { roads, widthAvailable } = parseRoads(roadsDocument, widthDocument)
  const shortest = parseRoute(shortestDocument, 'shortest')
  const riskAware = parseRoute(riskAwareDocument, 'risk-aware')

  if (
    shortest.metadata.original_start_lat !== riskAware.metadata.original_start_lat ||
    shortest.metadata.original_end_lat !== riskAware.metadata.original_end_lat
  ) {
    throw new Error('route files describe different scenarios')
  }

  const incident: OperationsData['incident'] = {
    latitude: shortest.metadata.original_end_lat,
    longitude: shortest.metadata.original_end_lon,
    snappedLatitude: shortest.metadata.end_snapped_lat,
    snappedLongitude: shortest.metadata.end_snapped_lon,
    snapDistanceM: shortest.metadata.end_snap_distance_m,
    node: shortest.metadata.end_node,
    floodMaskValue: shortest.metadata.flood_value_at_incident,
    floodValueSource: 'generated',
    isOriginal: true,
  }

  const relevantPositions: Position[] = [
    ...roads.flatMap((road) => road.coordinates),
    ...shortest.coordinates,
    ...riskAware.coordinates,
    [parsedConfig.emergency_base.longitude, parsedConfig.emergency_base.latitude],
    [incident.longitude, incident.latitude],
  ]
  const bounds = boundsFromPositions(relevantPositions)
  if (!bounds || !isWgs84Bounds(bounds)) {
    throw new Error('dataset bounds could not be established in EPSG:4326')
  }

  return {
    config: parsedConfig,
    roads,
    affectedRoads: roads.filter((road) => road.flood_status === 'POTENTIALLY_AFFECTED'),
    station: parsedConfig.emergency_base,
    incident,
    routingGraph,
    routes: { shortest, riskAware },
    comparison: buildComparison(shortest, riskAware),
    counts: buildCounts(roads, widthComparison),
    widthAvailable,
    floodOverlay: parseFloodOverlay(manifest, overlayBounds),
    bounds,
    manifest,
    datasetDateLabel: datasetDateLabel(manifest),
  }
}
