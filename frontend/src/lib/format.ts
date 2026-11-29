import type { Position } from '../types'

export function formatKm(metres: number | null | undefined, digits = 2): string {
  if (metres === null || metres === undefined || !Number.isFinite(metres)) return '—'
  return `${(metres / 1000).toFixed(digits)} km`
}

export function formatMetres(metres: number | null | undefined, digits = 1): string {
  if (metres === null || metres === undefined || !Number.isFinite(metres)) return '—'
  return `${metres.toFixed(digits)} m`
}

export function formatFractionAsPercent(
  fraction: number | null | undefined,
  digits = 1,
): string {
  if (fraction === null || fraction === undefined || !Number.isFinite(fraction)) return '—'
  return `${(fraction * 100).toFixed(digits)}%`
}

export function formatSignedMetres(metres: number | null | undefined): string {
  if (metres === null || metres === undefined || !Number.isFinite(metres)) return '—'
  const sign = metres > 0 ? '+' : metres < 0 ? '−' : ''
  return `${sign}${Math.abs(metres).toFixed(1)} m`
}

export function formatExposure(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return value.toFixed(1)
}

export function formatSignedCount(value: number): string {
  const sign = value > 0 ? '+' : value < 0 ? '−' : ''
  return `${sign}${Math.abs(value)}`
}

export function formatOsmId(value: number | number[]): string {
  const ids = Array.isArray(value) ? value : [value]
  if (ids.length === 1) return String(ids[0])
  if (ids.length <= 3) return ids.join(', ')
  return `${ids.slice(0, 3).join(', ')} +${ids.length - 3}`
}

export function formatCoordinate([lon, lat]: Position): string {
  return `${lat.toFixed(6)}, ${lon.toFixed(6)}`
}

export function formatHighway(value: string | string[] | undefined): string {
  if (!value) return 'Unclassified'
  if (Array.isArray(value)) return value.join(' / ')
  return value.replace(/_/g, ' ')
}

export function formatRoadName(value: string | null | undefined): string {
  return value && value.trim() !== '' ? value : 'Unnamed road segment'
}

export function formatDatasetDate(iso: string | null | undefined): string {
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

export type StatusTone = 'affected' | 'neutral' | 'unknown'

export function describeStatus(status: string | undefined): {
  label: string
  tone: StatusTone
} {
  switch (status) {
    case 'POTENTIALLY_AFFECTED':
      return { label: 'Potentially affected', tone: 'affected' }
    case 'NO_FLOOD_DETECTED_ON_CENTERLINE':
      return { label: 'No flood on centerline', tone: 'neutral' }
    case 'NO_FLOOD_DETECTED_ON_BUFFER':
      return { label: 'No flood in buffer', tone: 'neutral' }
    case 'UNKNOWN_WIDTH':
      return { label: 'Unknown width', tone: 'unknown' }
    case 'NO_VALID_RASTER_CELLS':
      return { label: 'No valid raster cells', tone: 'unknown' }
    default:
      return { label: status?.replace(/_/g, ' ').toLowerCase() ?? 'Unknown', tone: 'unknown' }
  }
}

export function widthSourceLabel(source: string | undefined): string {
  switch (source) {
    case 'width':
    case 'width_carriageway':
      return 'OSM width'
    case 'lanes_estimate':
      return 'Lane-based estimate'
    case 'highway_fallback':
      return 'Highway-class estimate'
    case 'UNKNOWN_WIDTH':
    case undefined:
      return 'Unknown width'
    default:
      return source.replace(/_/g, ' ')
  }
}
