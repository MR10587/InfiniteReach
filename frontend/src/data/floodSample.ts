import type { FloodOverlay } from '../types'
import { isInsideBounds } from './routing'

interface SampleCanvas {
  url: string
  width: number
  height: number
  context: CanvasRenderingContext2D
}

let canvasPromise: Promise<SampleCanvas> | null = null

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = () => reject(new Error('Flood overlay image could not be loaded'))
    image.src = url
  })
}

async function getSampleCanvas(overlay: FloodOverlay): Promise<SampleCanvas> {
  if (canvasPromise) {
    const existing = await canvasPromise
    if (existing.url === overlay.url) return existing
  }

  canvasPromise = loadImage(overlay.url).then((image) => {
    const canvas = document.createElement('canvas')
    canvas.width = image.naturalWidth
    canvas.height = image.naturalHeight
    const context = canvas.getContext('2d', { willReadFrequently: true })
    if (!context) throw new Error('Canvas 2D context is unavailable')
    context.drawImage(image, 0, 0)
    return {
      url: overlay.url,
      width: canvas.width,
      height: canvas.height,
      context,
    }
  })

  return canvasPromise
}

export async function sampleFloodOverlay(
  overlay: FloodOverlay | null,
  latitude: number,
  longitude: number,
): Promise<number | null> {
  if (!overlay) return null
  if (!isInsideBounds(overlay.bounds, longitude, latitude)) return null

  const canvas = await getSampleCanvas(overlay)
  const [[west, south], [east, north]] = overlay.bounds
  const u = (longitude - west) / (east - west)
  const v = (north - latitude) / (north - south)
  const column = Math.min(canvas.width - 1, Math.max(0, Math.floor(u * canvas.width)))
  const row = Math.min(canvas.height - 1, Math.max(0, Math.floor(v * canvas.height)))
  const pixel = canvas.context.getImageData(column, row, 1, 1).data
  return pixel[3] > 0 ? 1 : 0
}
