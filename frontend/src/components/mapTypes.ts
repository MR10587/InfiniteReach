export type LayerKey = 'flood' | 'roads' | 'affected' | 'shortest' | 'riskAware'

export type LayerVisibility = Record<LayerKey, boolean>

export const DEFAULT_LAYER_VISIBILITY: LayerVisibility = {
  flood: true,
  roads: true,
  affected: true,
  shortest: true,
  riskAware: true,
}
