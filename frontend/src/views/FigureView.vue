<template>
    <!-- Hidden page for paper figures (exploration/figures/export_figures.py): the query editor, the
         results and the history of a query given through window.__figure, at a fixed size and
         without the app header, so its panels can be screenshot and printed to cropped PDFs. -->
    <div class="figure_root" ref="root" :style="root_style" :data-print="print_panel ?? undefined">
        <!-- a recorded agent turn (prompt, thinking, tool calls with their graph changes, answer) -->
        <section v-if="layout.panels.includes('chat')" class="panel figure_chat" data-figure-panel="chat"
            :style="{ flex: `0 0 ${layout.chat_width}px` }">
            <div class="panel_body figure_chat_list">
                <template v-for="entry in chat" :key="entry.id">
                    <div v-if="entry.kind == 'user'" class="figure_chat_msg figure_chat_user">{{ entry.content }}</div>
                    <div v-else-if="entry.kind == 'assistant'" class="figure_chat_msg figure_chat_assistant">
                        <ChatMarkdown :content="entry.content" />
                    </div>
                    <ChatThinking v-else-if="entry.kind == 'thinking'" :entry="entry"></ChatThinking>
                    <ChatToolCall v-else-if="entry.kind == 'tool'" :call="entry.call"></ChatToolCall>
                    <div v-else-if="entry.kind == 'notice'" class="figure_chat_notice">{{ entry.content }}</div>
                </template>
            </div>
        </section>
        <section v-if="layout.panels.includes('editor')" class="panel figure_editor" data-figure-panel="editor">
            <div ref="editor_body" class="panel_body figure_editor_body" :style="{ zoom: layout.zoom }">
                <QueryBuilder v-if="store" :store="store" :diff="diff"></QueryBuilder>
            </div>
        </section>
        <!-- mounted before the first graph (like in the explore view): it picks its mode, and caches
             the results the diff compares against, when the query changes -->
        <ResultsView v-if="layout.panels.includes('results')" class="figure_results" data-figure-panel="results"
            :style="{ flex: `0 0 ${layout.results_width}px` }" :store="store" :query_string="query_string" :diff="diff">
        </ResultsView>
        <section v-if="layout.panels.includes('history')" class="panel figure_history" data-figure-panel="history"
            :style="{ flex: `0 0 ${layout.history_width}px` }">
            <div class="panel_body figure_history_list">
                <HistoryElement v-for="entry in history.reverse_entries" :key="entry.timestamp"
                    :entry="(entry as HistoryEntry)" class="figure_history_entry"></HistoryElement>
            </div>
        </section>
        <section v-if="layout.panels.includes('timecurve')" class="panel figure_timecurve" data-figure-panel="timecurve"
            :style="{ flex: `0 0 ${layout.history_width}px` }">
            <div class="panel_body">
                <TimeEmbeddingsOverlay :history="(history as QueryHistory)"></TimeEmbeddingsOverlay>
            </div>
        </section>
    </div>
</template>
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, shallowRef } from 'vue'
import type { QueryGraph } from '@/api/client.ts/Api'
import QueryBuilder from '@/components/explore/QueryBuilder.vue'
import ResultsView from '@/components/explore/ResultsView.vue'
import HistoryElement from '@/components/explore/history/HistoryElement.vue'
import TimeEmbeddingsOverlay from '@/components/explore/history/TimeEmbeddingsOverlay.vue'
import ChatMarkdown from '@/components/explore/chat/ChatMarkdown.vue'
import ChatThinking from '@/components/explore/chat/ChatThinking.vue'
import ChatToolCall from '@/components/explore/chat/ChatToolCall.vue'
import { replayHistory, type ChatEntry } from '@/utils/agent/agentSession'
import type { ChatHistoryEntry } from '@/utils/agent/protocol'
import { NodeLinkRepository } from '@/utils/sparql/store'
import { NodeLinkRepositoryDiff } from '@/utils/sparql/diff'
import { HistoryEntry, QueryHistory } from '@/utils/sparql/history'
import { fromGraphSubQuery, fromQueryGraph, toQueryGraph, type GraphSubQuery } from '@/utils/sparql/querygraph'
import { applyGraphChange, diffAgentGraphs } from '@/utils/agent/graph_sync'
import { jsonClone, parseJSON } from '@/utils/parsing'
import { nodesBox } from '@/utils/sparql/fit'
import type { SubjectNode } from '@/utils/sparql/representation'
import type { StoredHistoryEntry } from '@/utils/historySync'

type Panel = 'chat' | 'editor' | 'results' | 'history' | 'timecurve'
/** Node positions (top left, relative; the graph is centred) by subject id, overriding the automatic layout. */
type Positions = Record<string, [number, number]>

interface FigureLayout {
    width: number
    height: number
    panels: Panel[]
    results_width: number
    history_width: number
    chat_width: number
    /** CSS zoom of the query editor (larger graphs) */
    zoom: number
    colour_blind: boolean
}

const root = ref<HTMLElement | null>(null)
const editor_body = ref<HTMLElement | null>(null)
const layout = reactive<FigureLayout>({
    width: 1400, height: 600, panels: ['editor', 'results'], results_width: 520, history_width: 420, chat_width: 420, zoom: 1,
    colour_blind: false,
})
const store = ref(null as NodeLinkRepository | null)
const diff = shallowRef(null as NodeLinkRepositoryDiff | null)
const history = shallowRef(new QueryHistory())
const chat = ref([] as ChatEntry[])
const print_panel = ref(null as Panel | null)
const print_offset = reactive({ x: 0, y: 0 })
const errors: string[] = []
// the results only rerun when the query changes, like in the explore view
const query_string = computed(() => store.value?.generateQuery() ?? '')

const colour_blind_vars = {
    '--c-node-added': 'rgb(51,114,237)',
    '--c-node-removed': 'rgb(248,212,150)',
    '--c-node-changed': 'rgb(232,224,253)',
    '--c-node-added-light': 'rgba(51,114,237,0.506)',
    '--c-node-removed-light': 'rgba(248,212,150,0.506)',
    '--c-link-added': 'rgb(51,114,237)',
    '--c-link-removed': 'rgb(248,212,150)',
}
const root_style = computed(() => ({
    width: `${layout.width}px`,
    height: `${layout.height}px`,
    '--print-x': `${-print_offset.x}px`,
    '--print-y': `${-print_offset.y}px`,
    ...(layout.colour_blind ? colour_blind_vars : {}),
}))

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

function applyPositions(stores: (NodeLinkRepository | null)[], positions?: Positions) {
    for (const s of stores) {
        for (const node of s?.nodes ?? []) {
            const position = positions?.[node.internal_id]
            if (position) {
                node.x = position[0]
                node.y = position[1]
            }
        }
    }
}

function shift(stores: (NodeLinkRepository | null)[], dx: number, dy: number) {
    for (const s of stores) {
        for (const node of s?.nodes ?? []) {
            node.x += dx
            node.y += dy
        }
    }
}

/** The editor's size in graph coordinates (the editor is unscaled, but may be zoomed). */
function editorView() {
    const rect = editor_body.value?.getBoundingClientRect()
    return rect ? { width: rect.width / layout.zoom, height: rect.height / layout.zoom } : null
}

/** Moves the nodes of all stores by the same offset so their joint box is centred in the editor. */
function centre(stores: (NodeLinkRepository | null)[]) {
    const box = nodesBox(stores.flatMap((s) => s?.nodes ?? []) as SubjectNode[])
    const view = editorView()
    if (box && view) {
        shift(stores, view.width / 2 - (box.x + box.width / 2), view.height / 2 - (box.y + box.height / 2))
    }
}

/**
 * The offset that centres the rendered graph (incl. subquery boxes and link labels, which the
 * node boxes do not cover) in the editor, measured after the next frame.
 */
async function measuredOffset(): Promise<{ dx: number, dy: number } | null> {
    await nextTick()
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    const graph = editor_body.value?.querySelector('svg.query_build_wrapper > g:nth-of-type(2)') as SVGGraphicsElement | null
    const view = editorView()
    if (!graph || !view) {
        return null
    }
    const box = graph.getBBox()
    if (!(box.width > 0)) {
        return null
    }
    return { dx: view.width / 2 - (box.x + box.width / 2), dy: view.height / 2 - (box.y + box.height / 2) }
}

/** Subqueries compared without the editor-only fields, to find changed constraints. */
const subQueryKey = (sq: GraphSubQuery) => JSON.stringify(Object.entries(sq)
    .filter(([key, value]) => value !== null && value !== undefined && key != 'input_state' && key != 'vector')
    .sort(([a], [b]) => a.localeCompare(b)))

/**
 * Turns ``target`` into ``after`` in place: subjects, links and subqueries by id (added ones are laid
 * out next to their neighbours), and subqueries with the same id but other values replaced, so the
 * diff shows them as changed.
 */
function morph(target: NodeLinkRepository, after: QueryGraph) {
    const before = toQueryGraph(target)
    const change = diffAgentGraphs(before, after as any)
    applyGraphChange(target, change, { subjects: {}, links: {} })
    for (const subject of after.subjects ?? []) {
        const node = target.nodes.find((n) => n.internal_id == subject.id)
        const old_subject = before.subjects.find((s) => s.id == subject.id)
        if (!node || !old_subject) {
            continue
        }
        for (const sq of subject.subqueries ?? []) {
            const old = old_subject.subqueries.find((o) => o.id != null && String(o.id) == String(sq.id))
            if (old && subQueryKey(old) != subQueryKey(sq)) {
                node.subqueries = node.subqueries.map((present) =>
                    String(present.id) == String(sq.id) ? fromGraphSubQuery(sq, node) : present)
            }
        }
    }
}

const figure = {
    version: 1,
    /** Size and panels of the page (before load). */
    async setup(options: Partial<FigureLayout>) {
        Object.assign(layout, options)
        await nextTick()
    },
    /** Shows ``graph`` without change tracking. */
    async load(graph: QueryGraph, positions?: Positions) {
        diff.value = null
        const repository = fromQueryGraph(graph)
        applyPositions([repository], positions)
        centre([repository])
        store.value = repository
        const offset = await measuredOffset()
        if (offset) {
            shift([store.value], offset.dx, offset.dy)
        }
        await nextTick()
    },
    /**
     * Changes the shown graph into ``after`` with change tracking on, i.e. the diff against the loaded
     * graph in the editor and the results (which need the results of the loaded graph first).
     */
    async change(after: QueryGraph, positions?: Positions) {
        if (!store.value) {
            throw new Error('load() a graph first')
        }
        const old_store = jsonClone(store.value)
        const updated = jsonClone(store.value)
        morph(updated, after)
        // the loaded nodes keep their (centred) places, so added ones are placed next to them; given
        // positions only apply to the nodes added by the change
        const added = Object.fromEntries(Object.entries(positions ?? {})
            .filter(([id]) => !old_store.nodes.some((n) => n.internal_id == id)))
        applyPositions([updated], added)
        centre([old_store, updated])
        store.value = updated
        diff.value = new NodeLinkRepositoryDiff(old_store, updated)
        const offset = await measuredOffset()
        if (offset) {
            // the diff keeps copies of both graphs: built again from the moved ones
            shift([old_store, store.value], offset.dx, offset.dy)
            diff.value = new NodeLinkRepositoryDiff(old_store, store.value)
        }
        await nextTick()
    },
    /** History entries of the graphs in order, each diffed against the one before. */
    async history(graphs: QueryGraph[], positions?: Positions) {
        const result = new QueryHistory()
        let current: NodeLinkRepository | null = null
        for (const graph of graphs) {
            if (!current) {
                current = fromQueryGraph(graph)
            } else {
                current = jsonClone(current)
                morph(current, graph)
            }
            applyPositions([current], positions)
            result.tryAddEntry(current)
            // entries are keyed by their millisecond timestamp
            await sleep(5)
        }
        history.value = result
        await nextTick()
    },
    /** A history as downloaded from the explore view or saved in a session (<id>.history.json). */
    async historyFile(text: string) {
        const data = JSON.parse(text)
        history.value = Array.isArray(data)
            ? QueryHistory.fromStored(data as StoredHistoryEntry[])
            : parseJSON<QueryHistory>(text)
        await nextTick()
    },
    /**
     * The chat panel's entries: a recorded agent turn (export_figures.py --record-agent), with the
     * thinking blocks open if ``expand_thinking``.
     */
    async chat(history: ChatHistoryEntry[], expand_thinking = false) {
        chat.value = replayHistory(history).map((entry) =>
            entry.kind == 'thinking' ? { ...entry, expanded: expand_thinking } : entry)
        await nextTick()
    },
    /** Whether a panel still shows a loading animation. */
    busy(): boolean {
        return !!root.value?.querySelector('.loading_wrapper')
    },
    errors(): string[] {
        return [...errors]
    },
    /** The box of a panel (or of the whole figure) in CSS pixels, relative to the figure. */
    rect(panel: Panel | null = null) {
        const whole = root.value!.getBoundingClientRect()
        const element = panel ? root.value!.querySelector(`[data-figure-panel="${panel}"]`) : root.value
        if (!element) {
            return null
        }
        const r = element.getBoundingClientRect()
        return { x: r.left - whole.left, y: r.top - whole.top, width: r.width, height: r.height }
    },
    /** Prints only ``panel`` (moved to the page's top left), or the whole figure with null. */
    printOnly(panel: Panel | null) {
        const r = figure.rect(panel)
        print_panel.value = panel
        print_offset.x = panel && r ? r.x : 0
        print_offset.y = panel && r ? r.y : 0
        return r
    },
}
declare global {
    interface Window { __figure?: typeof figure }
}
window.__figure = figure
const onError = (e: ErrorEvent | PromiseRejectionEvent) => {
    errors.push(String('reason' in e ? e.reason : e.message))
}
window.addEventListener('error', onError)
window.addEventListener('unhandledrejection', onError)
onBeforeUnmount(() => {
    delete window.__figure
    window.removeEventListener('error', onError)
    window.removeEventListener('unhandledrejection', onError)
})
</script>
<style scoped>
.figure_root {
    display: flex;
    flex-direction: row;
    gap: var(--space-1);
    padding: var(--space-1);
    box-sizing: border-box;
    background: var(--c-surface, white);
}

.figure_editor {
    flex: 1 1 auto;
    min-width: 0;
}

.figure_editor_body {
    overflow: hidden;
}

.figure_chat_list {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    overflow: hidden;
}

.figure_chat_list > * {
    flex-shrink: 0;
}

.figure_chat_msg {
    font-size: var(--fs-sm);
    line-height: 1.4;
    white-space: pre-wrap;
    word-break: break-word;
    padding: var(--space-1) var(--space-2);
    border-radius: var(--radius);
}

.figure_chat_user {
    align-self: flex-end;
    max-width: 90%;
    background: var(--c-accent-soft);
    border: 1px solid var(--c-accent);
}

.figure_chat_assistant {
    align-self: flex-start;
    padding-left: 0;
    padding-right: 0;
}

.figure_chat_notice {
    font-size: var(--fs-xs);
    opacity: 0.8;
}

.figure_history_list {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    overflow: hidden;
}

.figure_history_entry {
    flex: 1 1 0;
    min-height: 0;
}

@media print {
    @page {
        margin: 0;
    }

    /* the printed panel at the page's top left, the others keep their space (no relayout) */
    .figure_root[data-print] {
        position: absolute;
        left: var(--print-x);
        top: var(--print-y);
    }

    .figure_root[data-print] > :not([data-figure-panel]),
    .figure_root[data-print="chat"] > [data-figure-panel]:not([data-figure-panel="chat"]),
    .figure_root[data-print="editor"] > [data-figure-panel]:not([data-figure-panel="editor"]),
    .figure_root[data-print="results"] > [data-figure-panel]:not([data-figure-panel="results"]),
    .figure_root[data-print="history"] > [data-figure-panel]:not([data-figure-panel="history"]),
    .figure_root[data-print="timecurve"] > [data-figure-panel]:not([data-figure-panel="timecurve"]) {
        visibility: hidden;
    }
}
</style>
