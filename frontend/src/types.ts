export type Position = [number, number]
export type Bounds = [[number, number], [number, number]]

export interface FeatureCollectionLike<P> {
  type: 'FeatureCollection'
  crs?: { type?: string; properties?: { name?: string } }
  metadata?: Record<string, unknown>
  features: Array<{
    type: 'Feature'
    geometry: { type: string; coordinates: unknown }
    properties: P
  }>
}

export interface EmergencyBase {
  name: string
  address: string
  latitude: number
  longitude: number
  source: string
  osm_type?: string
  osm_id?: number
  geocoded_at?: string
  verified?: boolean
  verification_notes?: string
}

export interface RoutingDefaults {
  risk_weight: number
  unknown_risk_fallback: number
  max_snap_distance_m: number
}

export interface AppConfig {
  emergency_base: EmergencyBase
  defaults: RoutingDefaults
}

export interface RoadProperties {
  osmid: number | number[]
  highway: string | string[]
  name?: string | null
  ref?: string | null
  length: number
  lanes?: unknown
  oneway?: unknown
  reversed?: unknown
  width?: unknown
  flooded_samples: number
  total_samples: number
  flooded_fraction: number
  flood_status: string
  sample_interval_m?: number
}

export interface WidthProperties {
  road_width_m?: number | null
  width_source?: string
  width_is_estimate?: boolean
  width_confidence?: string
  width_parse_reason?: string
  width_fallback_table_version?: string
  buffer_flooded_cells?: number
  buffer_total_cells?: number
  buffer_flooded_fraction?: number | null
  buffer_flood_status?: string
}

export interface RoadFeature extends RoadProperties, WidthProperties {
  featureId: number
  coordinates: Position[]
}

export interface RouteMetadata {
  route: string
  found: boolean
  risk_weight: number
  unknown_risk_fallback: number
  max_snap_distance_m: number
  original_start_lat: number
  original_start_lon: number
  original_end_lat: number
  original_end_lon: number
  start_node: number
  end_node: number
  start_snap_distance_m: number
  end_snap_distance_m: number
  start_snapped_lat: number
  start_snapped_lon: number
  end_snapped_lat: number
  end_snapped_lon: number
  flood_value_at_incident: number
  station_flood_samples_checked: number
  total_distance_m: number
  total_flood_exposure: number
  nonzero_flood_edges: number
  unknown_risk_edges: number
  edge_count: number
}

export interface RouteRecord {
  label: string
  metadata: RouteMetadata
  coordinates: Position[]
  crs: string
}

export interface RouteComparison {
  distanceDeltaM: number
  distanceDeltaPct: number | null
  exposureDelta: number
  exposureReductionPct: number | null
  nonzeroEdgeDelta: number
}

export interface GraphNode {
  id: number
  x: number
  y: number
  lon: number
  lat: number
}

export interface GraphEdge {
  u: number
  v: number
  key: [number, string, number]
  wayId: number
  geometry: [Position, Position]
  lengthM: number
  floodFraction: number
  riskSource: string
  cost: number
}

export interface RoutingGraphDocument {
  type: 'RoutingGraph'
  projectedCrs: string
  wgs84Crs: string
  metadata: {
    riskWeight: number
    unknownRiskFallback: number
    maxSnapDistanceM: number
    nodeCount: number
    directedEdgeCount: number
    rasterBoundsWgs84: Bounds
    sources?: string[]
    note?: string
  }
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export type FloodValueSource = 'generated' | 'overlay' | 'unavailable'

export interface IncidentState {
  latitude: number
  longitude: number
  snappedLatitude: number
  snappedLongitude: number
  snapDistanceM: number
  node: number
  floodMaskValue: number | null
  floodValueSource: FloodValueSource
  isOriginal: boolean
}

export interface ScenarioResult {
  incident: IncidentState
  routes: {
    shortest: RouteRecord
    riskAware: RouteRecord
  }
  comparison: RouteComparison
  bounds: Bounds
  source: 'generated' | 'browser'
}

export interface WidthComparison {
  feature_level?: {
    centerline_features?: number
    width_features?: number
    centerline_potentially_affected?: number
    buffer_potentially_affected?: number
    measured_width_features?: number
    estimated_width_features?: number
    unknown_width_features?: number
  }
  deduplicated_geometry_level?: {
    centerline_geometries?: number
    width_geometries?: number
    centerline_potentially_affected?: number
    buffer_potentially_affected?: number
  }
}

export interface DatasetManifest {
  product?: string
  operationalArea?: string
  datasetDate?: string | null
  datasetStatus?: string
  rasterSource?: string
  floodOverlayAvailable?: boolean
  sources?: Array<{ file: string; bytes: number; sha256: string }>
  notes?: string[]
}

export interface FloodOverlay {
  url: string
  bounds: Bounds
  floodedBounds: Bounds | null
  overlaySizePx: [number, number]
  note?: string
}

export interface DataCounts {
  analyzedFeatures: number
  affectedFeatures: number
  deduplicatedGeometries: number | null
  affectedDeduplicated: number | null
  bufferAffectedFeatures: number | null
  bufferAffectedDeduplicated: number | null
}

export interface OperationsData {
  config: AppConfig
  roads: RoadFeature[]
  affectedRoads: RoadFeature[]
  station: EmergencyBase
  incident: IncidentState
  routingGraph: RoutingGraphDocument | null
  routes: {
    shortest: RouteRecord
    riskAware: RouteRecord
  }
  comparison: RouteComparison
  counts: DataCounts
  widthAvailable: boolean
  floodOverlay: FloodOverlay | null
  bounds: Bounds
  manifest: DatasetManifest
  datasetDateLabel: string
}
