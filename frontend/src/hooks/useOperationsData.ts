import { useEffect, useState } from 'react'
import { loadOperationsData } from '../data/loadData'
import type { OperationsData } from '../types'

export type DataLoadState =
  | { status: 'loading'; data: null; error: null }
  | { status: 'ready'; data: OperationsData; error: null }
  | { status: 'error'; data: null; error: string }

export function useOperationsData(): DataLoadState {
  const [state, setState] = useState<DataLoadState>({
    status: 'loading',
    data: null,
    error: null,
  })

  useEffect(() => {
    const controller = new AbortController()
    loadOperationsData(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) {
          setState({ status: 'ready', data, error: null })
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        const message = error instanceof Error ? error.message : 'Unknown data loading error'
        setState({ status: 'error', data: null, error: message })
      })

    return () => controller.abort()
  }, [])

  return state
}
