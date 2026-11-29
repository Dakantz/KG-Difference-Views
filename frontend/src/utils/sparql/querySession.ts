// Query sessions of the explore view (backend query_session.py, /{config_id}/query-sessions): the
// editor's query (SPARQL and the serialized visual query) and its edit history, saved on the
// server so a session can be reopened by its id, after a restart or in another browser. The calls
// of a session name its configuration, so a delayed save never goes to another one.
// The random session id is the access to a session: the backend lists no sessions of its own accord,
// only those whose ids are sent, so the browser keeps the ids of its sessions (knownQuerySessions).
import type { HistoryRecord, QuerySessionState, QuerySessionSummary } from '@/api/client.ts/Api'
import { api, configBaseUrl } from '@/utils/api'
import type { HistoryUpdate, StoredHistoryEntry } from '@/utils/historySync'

export type { QuerySessionState, QuerySessionSummary }

/** Session ids the backend accepts (they name its save files). */
export const QUERY_SESSION_ID_PATTERN = /^[A-Za-z0-9_-]{1,64}$/

export function newQuerySessionId(): string {
    return crypto.randomUUID()
}

/** The most sessions remembered per configuration (and listed; the backend accepts at most 100). */
const MAX_KNOWN_SESSIONS = 100
const knownKey = (config_id: string) => `onset:${config_id}:query-sessions`

/** Ids of the sessions this browser created or opened in ``config_id``, most recently used first. */
export function knownQuerySessions(config_id: string): string[] {
    try {
        const ids = JSON.parse(localStorage.getItem(knownKey(config_id)) ?? '[]')
        return Array.isArray(ids) ? ids.filter((id) => typeof id == 'string' && QUERY_SESSION_ID_PATTERN.test(id)) : []
    } catch {
        return []
    }
}

/** Remembers ``sid`` as the most recently used session of ``config_id`` in this browser. */
export function rememberQuerySession(config_id: string, sid: string) {
    const ids = [sid, ...knownQuerySessions(config_id).filter((id) => id != sid)].slice(0, MAX_KNOWN_SESSIONS)
    try {
        localStorage.setItem(knownKey(config_id), JSON.stringify(ids))
    } catch {
        // not listed later; still reachable by its id
    }
}

export function querySessions(config_id: string) {
    const params = { baseURL: configBaseUrl(config_id) }
    const s = api.querySessions
    return {
        /** summaries of the sessions ``ids`` that exist on the server (repeated ``ids=`` parameters) */
        list: (ids: string[]) => ids.length
            ? s.listQuerySessionsQuerySessionsGet({ ids: ids.slice(0, MAX_KNOWN_SESSIONS) },
                { ...params, paramsSerializer: { indexes: null } }).then((r) => r.data)
            : Promise.resolve([] as QuerySessionSummary[]),
        /** ``create: false``: fails with 404 instead of creating an unknown session */
        state: (sid: string, create = true) =>
            s.getQuerySessionQuerySessionsSessionIdGet(sid, { create }, params).then((r) => r.data),
        setQuery: (sid: string, query: string, visual_query: string | null) =>
            s.putQuerySessionQueryQuerySessionsSessionIdQueryPut(sid, { query, visual_query }, params).then((r) => r.data),
        history: (sid: string): Promise<StoredHistoryEntry[]> =>
            s.getQuerySessionHistoryQuerySessionsSessionIdHistoryGet(sid, params).then((r) => r.data as HistoryRecord[]),
        patchHistory: (sid: string, update: HistoryUpdate) =>
            s.patchQuerySessionHistoryQuerySessionsSessionIdHistoryPatch(sid, update, params).then((r) => r.data),
    }
}
