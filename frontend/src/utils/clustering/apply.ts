// The explore view provides how a component deep in the results (the cluster popout of the
// plot) applies a change to the editor graph, like the progressive panel's apply event.
import type { InjectionKey } from 'vue'
import type { GraphChange, GraphDetails } from '@/utils/agent/protocol'

export type ApplyEditorChange = (change: GraphChange, details: GraphDetails) => void

export const APPLY_CLUSTER_CHANGE: InjectionKey<ApplyEditorChange> = Symbol('apply-cluster-change')
