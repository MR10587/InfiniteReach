import { createHash } from 'node:crypto'
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(here, '..')
const repoRoot = path.resolve(frontendRoot, '..')
const destDir = path.join(frontendRoot, 'public', 'data')

const requiredFiles = [
  ['config.json', 'config.json'],
  ['outputs/roads_analysis.geojson', 'roads_analysis.geojson'],
  ['outputs/shortest_route.geojson', 'shortest_route.geojson'],
  ['outputs/risk_aware_route.geojson', 'risk_aware_route.geojson'],
]

const optionalFiles = [
  ['outputs/width_experiment/roads_width_analysis.geojson', 'roads_width_analysis.geojson'],
  ['outputs/width_experiment/width_comparison.json', 'width_comparison.json'],
]

function source(relativePath) {
  return path.join(repoRoot, ...relativePath.split('/'))
}

function sha256(filePath) {
  return createHash('sha256').update(readFileSync(filePath)).digest('hex')
}

function readJson(relativePath, label, validator) {
  const filePath = source(relativePath)
  let document
  try {
    document = JSON.parse(readFileSync(filePath, 'utf8'))
  } catch (error) {
    throw new Error(`${label} is not valid JSON: ${error.message}`)
  }
  const problem = validator?.(document)
  if (problem) throw new Error(`${label}: ${problem}`)
  return document
}

function maybeReadJson(relativePath, label, validator) {
  const filePath = source(relativePath)
  if (!existsSync(filePath)) return null
  return readJson(relativePath, label, validator)
}

function assertFeatureCollection(document, label) {
  if (document?.type !== 'FeatureCollection' || !Array.isArray(document.features)) {
    return 'expected a GeoJSON FeatureCollection with a features array'
  }
  if (document.features.length === 0) return 'contains no features'
  return null
}

function assertRoute(document, label) {
  const collectionProblem = assertFeatureCollection(document, label)
  if (collectionProblem) return collectionProblem
  const metadata = document.metadata ?? document.features[0]?.properties
  for (const key of ['total_distance_m', 'total_flood_exposure', 'nonzero_flood_edges']) {
    if (!Number.isFinite(metadata?.[key])) return `route metadata is missing numeric ${key}`
  }
  if (document.features[0]?.geometry?.type !== 'LineString') {
    return 'route geometry must be a LineString'
  }
  return null
}

function assertRoutingGraph(document, config) {
  if (document?.type !== 'RoutingGraph') return 'expected type RoutingGraph'
  if (document.projectedCrs !== 'EPSG:25832' || document.wgs84Crs !== 'EPSG:4326') {
    return 'unexpected coordinate systems'
  }
  const metadata = document.metadata
  const defaults = config?.defaults
  for (const key of ['riskWeight', 'unknownRiskFallback', 'maxSnapDistanceM']) {
    if (!Number.isFinite(metadata?.[key])) return `metadata is missing numeric ${key}`
  }
  if (
    metadata.riskWeight !== defaults?.risk_weight ||
    metadata.unknownRiskFallback !== defaults?.unknown_risk_fallback ||
    metadata.maxSnapDistanceM !== defaults?.max_snap_distance_m
  ) {
    return 'routing parameters do not match config.json; rerun build_routing_graph.py'
  }
  if (!Array.isArray(document.nodes) || document.nodes.length === 0) {
    return 'nodes must be a non-empty array'
  }
  if (!Array.isArray(document.edges) || document.edges.length === 0) {
    return 'edges must be a non-empty array'
  }
  if (
    !Array.isArray(metadata.rasterBoundsWgs84) ||
    metadata.rasterBoundsWgs84.length !== 2
  ) {
    return 'metadata.rasterBoundsWgs84 must be a WGS84 bounds pair'
  }
  return null
}

function datasetDate() {
  const dataDir = source('data')
  const raster = readdirSync(dataDir).find((name) => /^ortho_.*_mask.*\.tif$/i.test(name))
  const match = raster?.match(/_(\d{4})(\d{2})(\d{2})_/)
  if (!match) return null
  return `${match[1]}-${match[2]}-${match[3]}`
}

function main() {
  mkdirSync(destDir, { recursive: true })

  const graphPath = path.join(destDir, 'routing_graph.json')
  if (!existsSync(graphPath)) {
    throw new Error(
      'missing frontend/public/data/routing_graph.json; run scripts/build_routing_graph.py first',
    )
  }

  const config = readJson('config.json', 'config.json', (doc) =>
    doc?.emergency_base && doc?.defaults ? null : 'missing emergency_base or defaults',
  )

  const documents = {
    config,
    routingGraph: readJson(
      'frontend/public/data/routing_graph.json',
      'browser routing graph',
      (doc) => assertRoutingGraph(doc, config),
    ),
    shortestRoute: readJson(
      'outputs/shortest_route.geojson',
      'shortest route',
      (doc) => assertRoute(doc, 'shortest route'),
    ),
    riskAwareRoute: readJson(
      'outputs/risk_aware_route.geojson',
      'risk-aware route',
      (doc) => assertRoute(doc, 'risk-aware route'),
    ),
    roads: readJson(
      'outputs/roads_analysis.geojson',
      'road analysis',
      (doc) => assertFeatureCollection(doc, 'road analysis'),
    ),
    widthRoads: maybeReadJson(
      'outputs/width_experiment/roads_width_analysis.geojson',
      'width analysis',
      (doc) => assertFeatureCollection(doc, 'width analysis'),
    ),
    widthComparison: maybeReadJson(
      'outputs/width_experiment/width_comparison.json',
      'width comparison',
      (doc) =>
        doc?.feature_level && doc?.deduplicated_geometry_level
          ? null
          : 'missing feature_level or deduplicated_geometry_level',
    ),
  }

  const firstRoadProps = documents.roads.features[0].properties ?? {}
  for (const key of ['osmid', 'highway', 'length', 'flooded_fraction', 'flood_status']) {
    if (!(key in firstRoadProps)) {
      throw new Error(`road analysis properties are missing ${key}`)
    }
  }

  const copied = []
  for (const [relativePath, fileName] of requiredFiles) {
    const from = source(relativePath)
    if (!existsSync(from)) throw new Error(`missing required source file: ${relativePath}`)
    copyFileSync(from, path.join(destDir, fileName))
    copied.push({ file: fileName, bytes: readFileSync(from).length, sha256: sha256(from) })
  }

  for (const [relativePath, fileName] of optionalFiles) {
    const from = source(relativePath)
    if (existsSync(from)) {
      copyFileSync(from, path.join(destDir, fileName))
      copied.push({ file: fileName, bytes: readFileSync(from).length, sha256: sha256(from) })
    }
  }

  copied.push({
    file: 'routing_graph.json',
    bytes: readFileSync(graphPath).length,
    sha256: sha256(graphPath),
  })

  const overlayPath = path.join(destDir, 'flood_mask_overlay.png')
  const boundsPath = path.join(destDir, 'flood_mask_bounds.json')
  const overlayAvailable = existsSync(overlayPath) && existsSync(boundsPath)

  const manifest = {
    product: 'INFINITE REACH',
    operationalArea: 'Blessem, Germany',
    datasetDate: datasetDate(),
    datasetStatus: 'Historical simulation',
    rasterSource: 'data/ortho_blessem_20210718_mask_v.01.24.tif',
    widthAnalysisAvailable: documents.widthRoads !== null,
    floodOverlayAvailable: overlayAvailable,
    sources: copied,
    notes: [
      'Static generated files only; no backend API is used.',
      'Road coordinates are projected and transformed in the browser before display.',
      'The flood mask is never loaded as a GeoTIFF in the browser.',
      'Click-to-relocate routing uses the exported graph and writes no generated files.',
    ],
  }
  writeFileSync(
    path.join(destDir, 'dataset_manifest.json'),
    `${JSON.stringify(manifest, null, 2)}\n`,
    'utf8',
  )

  console.log(`Prepared ${copied.length} data files in frontend/public/data`)
  console.log(`Flood overlay: ${overlayAvailable ? 'available' : 'not generated'}`)
}

try {
  main()
} catch (error) {
  console.error(`ERROR: ${error.message}`)
  process.exit(1)
}
