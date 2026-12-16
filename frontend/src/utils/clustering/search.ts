// Cluster search: attributes (and combinations of them) of the knowledge graph that recreate
// the clusters drawn on a projection. The backend streams the rules as they are scored over
// the WebSocket `/{config_id}/clusters/ws` (protocol in backend/src/assistant/progressive/clusters.py):
//     client -> server  search {request_id, request}, cancel {}
//     server -> client  start {universe, clusters, attribute_count}, rules {depth, rules},
//                       progress {done, total}, done {summary}, error {message}
// One socket per search: a new search (or abort) closes the previous one, which cancels it.
import type {
    ClusterInfo, ClusterRule, ClusterSearchRequest as ApiClusterSearchRequest, ClusterSearchResult,
} from '@/api/client.ts/Api'
import { configWebSocketUrl, requireActiveConfig } from '@/utils/api'
import type { EditorQueryGraph } from '@/utils/sparql/querygraph'

export type ClusterSearchRequest = Omit<ApiClusterSearchRequest, 'graph'> & { graph: EditorQueryGraph }
/** the done event's fields: attributes scored and failed, instances found, endpoint queries */
export type ClusterSearchSummary = Omit<ClusterSearchResult, 'universe' | 'clusters' | 'rules'>

export interface ClusterSearchState {
    /** instance keys in the order of the rules' `matched` indices */
    universe: string[]
    clusters: ClusterInfo[]
    rules: ClusterRule[]
    attribute_count: number
    done: number
    summary: ClusterSearchSummary | null
}

type ServerEvent =
    | { type: 'start', request_id: string, universe: string[], clusters: ClusterInfo[], attribute_count: number }
    | { type: 'rules', request_id: string, depth: number, rules: ClusterRule[] }
    | { type: 'progress', request_id: string, done: number, total: number }
    | ({ type: 'done', request_id: string } & ClusterSearchSummary)
    | { type: 'error', request_id: string | null, message: string }

let counter = 0

/**
 * Runs a search; `onUpdate` receives the state so far (at most once per frame) while rules
 * stream in. Resolves with the final state, rejects with the backend's error or an
 * AbortError when `signal` is aborted.
 */
export function searchClusters(request: ClusterSearchRequest, signal: AbortSignal,
    onUpdate: (state: ClusterSearchState) => void): Promise<ClusterSearchState> {
    return new Promise((resolve, reject) => {
        const abortError = () => new DOMException('Aborted', 'AbortError')
        if (signal.aborted) {
            reject(abortError())
            return
        }
        const request_id = `c${++counter}`
        const state: ClusterSearchState = {
            universe: [], clusters: [], rules: [], attribute_count: 0, done: 0, summary: null,
        }
        let frame: ReturnType<typeof setTimeout> | null = null
        let settled = false
        const snapshot = (): ClusterSearchState => ({ ...state, rules: [...state.rules] })
        const update = () => {
            if (frame) {
                return
            }
            frame = setTimeout(() => {
                frame = null
                if (!settled) {
                    onUpdate(snapshot())
                }
            }, 16)
        }
        const socket = new WebSocket(configWebSocketUrl(requireActiveConfig(), '/clusters/ws'))
        const finish = (error?: unknown) => {
            if (settled) {
                return
            }
            settled = true
            if (frame) {
                clearTimeout(frame)
            }
            socket.onclose = null
            socket.close()
            if (error) {
                reject(error)
            } else {
                resolve(snapshot())
            }
        }
        signal.addEventListener('abort', () => finish(abortError()), { once: true })
        socket.onopen = () => socket.send(JSON.stringify({ type: 'search', request_id, request }))
        socket.onerror = () => finish(new Error('The cluster search connection failed'))
        socket.onclose = () => finish(new Error('The cluster search connection closed'))
        socket.onmessage = (message) => {
            let event: ServerEvent
            try {
                event = JSON.parse(message.data)
            } catch (e) {
                console.error('Invalid cluster search message', message.data, e)
                return
            }
            if (event.request_id != request_id) {
                if (event.type == 'error') {
                    finish(new Error(event.message))
                }
                return
            }
            switch (event.type) {
                case 'start':
                    state.universe = event.universe
                    state.clusters = event.clusters
                    state.attribute_count = event.attribute_count
                    break
                case 'rules':
                    state.rules.push(...event.rules)
                    break
                case 'progress':
                    state.done = event.done
                    state.attribute_count = event.total
                    break
                case 'done': {
                    const { type: _type, request_id: _id, ...summary } = event
                    state.summary = summary
                    finish()
                    return
                }
                case 'error':
                    finish(new Error(event.message))
                    return
            }
            update()
        }
    })
}

/** The best rules of a cluster: by F1, then precision; at most `limit`. */
export function topRules(rules: ClusterRule[], cluster: number, limit: number): ClusterRule[] {
    return rules
        .filter((rule) => rule.cluster == cluster)
        .sort((a, b) => b.f1 - a.f1 || b.precision - a.precision || a.conditions.length - b.conditions.length)
        .slice(0, limit)
}

// --- cluster editing -----------------------------------------------------------------

/** Distinct colours of clusters (Tableau 10), noise/unassigned is grey. */
export const CLUSTER_COLORS = [
    '#4e79a7', '#f28e2b', '#e15759', '#76b7b2', '#59a14f',
    '#edc948', '#b07aa1', '#ff9da7', '#9c755f', '#bab0ac',
]
export const UNASSIGNED_COLOR = '#c8c8c8'

export function clusterColor(cluster: number): string {
    return cluster < 0 ? UNASSIGNED_COLOR : CLUSTER_COLORS[cluster % CLUSTER_COLORS.length]
}

