import type { DatasetManifest } from '../types'
import { Icon } from './Icon'

interface DataStatusIndicatorProps {
  manifest: DatasetManifest
}

export function DataStatusIndicator({ manifest }: DataStatusIndicatorProps) {
  const fileCount = manifest.sources?.length ?? 0
  const overlayState = manifest.floodOverlayAvailable
    ? 'Flood overlay derived'
    : 'Flood overlay not generated'

  return (
    <div className="data-status">
      <div className="data-status__row">
        <Icon name="database" size={14} />
        <span>Static outputs loaded</span>
      </div>
      <div className="data-status__detail">
        {fileCount} validated files · {overlayState}
      </div>
      <div className="data-status__detail">No live telemetry or backend API</div>
    </div>
  )
}
