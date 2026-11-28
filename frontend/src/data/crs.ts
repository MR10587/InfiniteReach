import proj4 from 'proj4'
import type { Bounds, Position } from '../types'

export const WGS84 = 'EPSG:4326'
export const PROJECTED = 'EPSG:25832'

proj4.defs(PROJECTED, '+proj=utm +zone=32 +datum=WGS84 +units=m +no_defs +type=crs')

export function crsFromDocument(
  document: { crs?: { properties?: { name?: string } } } | null | undefined,
  fallback: string,
): string {
  const name = document?.crs?.properties?.name
  if (typeof name !== 'string' || name.trim() === '') return fallback

  const urnMatch = name.match(/EPSG::?(\d+)/i)
  if (urnMatch) return `EPSG:${urnMatch[1]}`

  const plainMatch = name.match(/EPSG:(\d+)/i)
  return plainMatch ? `EPSG:${plainMatch[1]}` : fallback
}

export function transformPosition(position: Position, from: string, to = WGS84): Position {
  if (from === to) return [position[0], position[1]]
  const [x, y] = proj4(from, to, [position[0], position[1]])
  return [x, y]
}

export function transformLine(coordinates: Position[], from: string, to = WGS84): Position[] {
  return coordinates.map((position) => transformPosition(position, from, to))
}

export function isFinitePosition(value: unknown): value is Position {
  return (
    Array.isArray(value) &&
    value.length >= 2 &&
    typeof value[0] === 'number' &&
    typeof value[1] === 'number' &&
    Number.isFinite(value[0]) &&
    Number.isFinite(value[1])
  )
}

export function boundsFromPositions(positions: Position[]): Bounds | null {
  if (positions.length === 0) return null

  let west = Infinity
  let south = Infinity
  let east = -Infinity
  let north = -Infinity

  for (const [lon, lat] of positions) {
    west = Math.min(west, lon)
    south = Math.min(south, lat)
    east = Math.max(east, lon)
    north = Math.max(north, lat)
  }

  return [
    [west, south],
    [east, north],
  ]
}

export function isWgs84Bounds(bounds: Bounds): boolean {
  return bounds.every(([lon, lat]) => lon >= -180 && lon <= 180 && lat >= -90 && lat <= 90)
}
