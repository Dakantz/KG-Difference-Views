<template>
    <div class="result_plot_wrapper" :class="{ result_plot_figure: figure_mode }" ref="plot_container">
        <div v-if="!figure_mode && (attribute_toggle || dr_active)" class="toolbar result_plot_toolbar">
            <OnsetBtn v-if="attribute_toggle" size="small" icon="mdi-scatter-plot" :model-value="use_attribute_dr"
                :active="!attribute_forced"
                :title="attribute_forced
                    ? 'Three or more attributes are shown as a 2D projection of all of them'
                    : 'Show the instances as a 2D projection of all selected attributes'"
                @update:model-value="(on: boolean) => dr.attributes = on">Project attributes</OnsetBtn>
            <label v-if="dr_active" class="result_plot_field" title="Dimensionality reduction to 2D">
                Projection
                <select v-model="dr.method" class="text_input">
                    <option v-for="m in DR_METHODS" :key="m.value" :value="m.value">{{ m.label }}</option>
                </select>
            </label>
            <label v-if="dr_active && color_options.length" class="result_plot_field" title="Colour of the points">
                Colour
                <select v-model="dr.color_id" class="text_input">
                    <option :value="null">{{ color_options[0].label }} (default)</option>
                    <option value="">none</option>
                    <option v-for="o in color_options" :key="o.id" :value="o.id">{{ o.label }}</option>
                </select>
            </label>
            <span class="toolbar_spacer"></span>
            <OnsetBtn v-if="apply_change && ui_data.chart_mode == ChartMode.DIM_REDUCED && cluster.points.length >= 3 && !ui_data.loading"
                size="small" :toggleable="false" icon="mdi-chart-bubble"
                title="Cluster the points (suggested, then corrected by hand) and search the knowledge graph for attributes that recreate the clusters"
                @click="openClusters">Clusters</OnsetBtn>
        </div>
        <!-- the plot or the spinner; the toolbar above and the message below keep their place -->
        <div class="result_plot_stage" ref="stage_ref">
            <Loading v-if="ui_data.loading"></Loading>
            <div v-else-if="has_chart" class="result_plot_container">
                <div ref="canvas_ref" class="result_plot_canvas">
                    <VuePlotly :data="chart_data" :layout="shown_layout" :config="{
                        displayModeBar: false,
                    }"></VuePlotly>
                    <PlotLegend v-if="legend" :legend="legend" :host="canvas_ref" :collapsible="!figure_mode"></PlotLegend>
                </div>
                <OnsetBtn v-if="!figure_mode" @click="initDownloadData" :toggleable="false" size="small" icon="mdi-download">Download Data
                </OnsetBtn>
            </div>
        </div>
        <div v-if="ui_data.message && !ui_data.loading" class="message result_plot_message"
            :class="{ result_plot_message_only: !has_chart }" ref="message_ref">{{ ui_data.message }}</div>
        <Teleport to="body">
            <ClusterDialog v-if="cluster.open && cluster.graph" :points="cluster.points" :left_out="cluster.left_out"
                :graph="cluster.graph" :subject_id="cluster.subject?.internal_id ?? null"
                :subject_label="cluster.subject?.label ?? 'groups'" :note="cluster.note"
                :initial="cluster_memory.get(cluster.key) ?? null" @close="cluster.open = false"
                @assignment="(a) => cluster_memory.set(cluster.key, a)" @apply="applyClusterRule"></ClusterDialog>
        </Teleport>
    </div>
</template>
<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, defineProps, watch, computed, reactive, inject } from 'vue'
import { FIGURE_MODE, FIGURE_PLOT_LEGEND } from '@/utils/figure'
import { Bar } from 'vue-chartjs'
import type { NodeLinkRepository } from '@/utils/sparql/store';
import { AggregateFunction, QueryProp, SubQueryType } from '@/utils/sparql/representation';
import Loading from '../../ui/Loading.vue';

import * as Plotly from "plotly.js-dist";
import { VuePlotly } from '@clalarco/vue3-plotly';
import type { NodeLinkRepositoryDiff } from '@/utils/sparql/diff';
import { ChartMode, PropSpecificType, PropType } from '@/utils/result-plot/plot-types';
import { bucketizeData, analyzeProps, buildChartTraces, combineTraces, downloadDataAsCSV, propColumn, tensorProps, type TraceData } from '@/utils/result-plot/plot-builder';
import { buildEmbeddingDiffTraces, projectionLegend } from '@/utils/result-plot/plot-embedding-builder';
import PlotLegend from './PlotLegend.vue';
import { PlotCache, PlotCacheEntry } from '@/utils/result-plot/plot-cache';
import { jsonClone } from '@/utils/parsing';
import OnsetBtn from '@/components/ui/OnsetBtn.vue';
import { api } from '@/utils/api'
import ClusterDialog, { type ClusterAssignment, type ClusterPoint } from './ClusterDialog.vue'
import { APPLY_CLUSTER_CHANGE } from '@/utils/clustering/apply'
import type { GraphChange, GraphDetails } from '@/utils/agent/protocol'
import { toQueryGraph, type EditorQueryGraph } from '@/utils/sparql/querygraph'
import { GeoProp, type SubjectNode } from '@/utils/sparql/representation'
import { readableName } from '@/utils/sparql/querymapper'
import { buildEmbeddingPlotData, hoverText } from '@/utils/result-plot/plot-embedding-builder'
import { PropType as AnalyzedPropType, type AnalyzedProp } from '@/utils/result-plot/plot-types'

const { store, query_string, diff, refresh } = defineProps({
    store: {
        type: Object as () => NodeLinkRepository,
        required: true
    },
    query_string: {
        type: String,
        required: true
    },
    diff: {
        type: Object as () => NodeLinkRepositoryDiff | null,
        default: null
    },
    refresh: {
        type: Number,
        default: 0
    }
})
const plot_container = ref<HTMLDivElement | null>(null)
const message_ref = ref<HTMLDivElement | null>(null)
const stage_ref = ref<HTMLDivElement | null>(null)
// room of the download button below the plot
const DOWNLOAD_ROW = 36
// paper figures (FigureView): the plot fills the panel (also when it is resized), tight margins
const figure_mode = inject(FIGURE_MODE, false)
// the figure page can leave the legend out (spec plot_legend)
const figure_legend = inject(FIGURE_PLOT_LEGEND, null)
const canvas_ref = ref<HTMLDivElement | null>(null)
const container_size = reactive({ width: 0, height: 0, message: 0 })
const FIGURE_MARGIN = { l: 8, r: 8, b: 8, pad: 2 }
const shown_layout = computed(() => {
    const options = chart_options.value
    if (!figure_mode || !(container_size.width > 0)) {
        return options
    }
    // Plotly's legend: the previous and current traces of a chart (projections have PlotLegend)
    const legend = chart_data.value.length > 1 && ui_data.chart_mode != ChartMode.DIM_REDUCED
    const title = !!options.title?.text
    return {
        ...options,
        autosize: false,
        width: container_size.width,
        height: Math.max(100, container_size.height - container_size.message),
        // the axis titles and tick labels get their room by automargin
        margin: { ...FIGURE_MARGIN, t: (title ? 36 : 8) + (legend ? 24 : 0) },
        title: title ? { ...(options.title as object), y: 1, yanchor: 'top', yref: 'container', pad: { t: 8 } } : options.title,
        legend: { orientation: 'h', x: 0.5, xanchor: 'center', y: 1, yanchor: 'bottom' },
        xaxis: { ...options.xaxis, automargin: true },
        yaxis: { ...options.yaxis, automargin: true },
    } as Plotly.Layout
})
const measureContainer = () => {
    const rect = plot_container.value?.getBoundingClientRect()
    if (rect) {
        container_size.width = Math.floor(rect.width)
        container_size.height = Math.floor(rect.height)
    }
    container_size.message = message_ref.value?.getBoundingClientRect().height ?? 0
}
const resize_observer = figure_mode && typeof ResizeObserver != 'undefined' ? new ResizeObserver(measureContainer) : null
watch(message_ref, () => measureContainer(), { flush: 'post' })
onBeforeUnmount(() => resize_observer?.disconnect())
const chart_mode = ref(ChartMode.BAR)
const result_set = ref([] as Record<string, any>[])
const chart_data = ref<TraceData[]>([] as TraceData[])
/** something to plot: a trace with values (not after an error or before the first load) */
const has_chart = computed(() => chart_data.value.some((trace) => {
    const t = trace as { x?: unknown[], y?: unknown[], z?: unknown[] }
    return (t.x?.length ?? 0) > 0 || (t.y?.length ?? 0) > 0 || (t.z?.length ?? 0) > 0
}))
/** the legend of a projection's colours (none for other charts, or if the figure leaves it out) */
const legend = computed(() => ui_data.chart_mode == ChartMode.DIM_REDUCED && (figure_legend?.value ?? true)
    ? projectionLegend(chart_data.value)
    : null)
const chart_options = ref({
    bargap: 0.05,
    bargroupgap: 0.2,
    title: {
        text: ""
    },
    xaxis: {
        title: {
            text: "Value"
        }
    },
    yaxis: {
        title: {
            text: "Count"
        }
    },
    dragmode: false,
    hovermode: 'closest'
} as Plotly.Layout)

const diff_options = reactive({
    plot_cache: new PlotCache(),
})
const ui_data = reactive({
    chart_mode: ChartMode.BAR,
    loading: false,
    message: null as string | null,
    buckets: 20
})

// --- 2D projections: of tensors, or of all selected attributes (dim-reduce/attributes) ---
const DR_METHODS = [
    { value: 'umap', label: 'UMAP' },
    { value: 'tsne', label: 't-SNE' },
    { value: 'pca', label: 'PCA' },
    { value: 'mds', label: 'MDS' },
    { value: 'isomap', label: 'Isomap' },
]
const dr = reactive({
    method: 'umap',
    /** project two attributes as well (three or more always are) */
    attributes: false,
    /** query_id of the colour, null for the default (the first), '' for none */
    color_id: null as string | null,
})
/** the attributes of the query: its non-tensor query props (not geometries) */
const attributeProps = (repository: NodeLinkRepository): QueryProp[] => {
    const tensors = new Set(tensorProps(repository).map((p) => p.id))
    return repository.nodes
        .flatMap((node) => node.subqueries || [])
        .filter((sq) => sq?.constraint_type == SubQueryType.QUERY_PROP && !tensors.has(sq.id) && !(sq instanceof GeoProp)) as QueryProp[]
}
/**
 * Nodes counted in an aggregate query (COUNT/COUNT DISTINCT/SUM/...: numbers per group, e.g.
 * the ships per country); not grouped or sampled ones, whose columns are instances.
 */
const countedNodes = (repository: NodeLinkRepository): SubjectNode[] => repository.hasAggregation()
    ? repository.nodes.filter((node) => {
        const aggregate = repository.nodeAggregate(node)
        return aggregate != null && aggregate != AggregateFunction.SAMPLE
    })
    : []
const query_props = computed(() => ({ tensors: tensorProps(store), attributes: attributeProps(store), counted: countedNodes(store) }))
/** the projected columns: the attributes, in an aggregate query also the counted nodes */
const feature_count = computed(() => query_props.value.attributes.length + query_props.value.counted.length)
const attribute_toggle = computed(() => query_props.value.tensors.length == 0 && feature_count.value >= 2)
const attribute_forced = computed(() => attribute_toggle.value && feature_count.value >= 3)
const use_attribute_dr = computed(() => attribute_toggle.value && (attribute_forced.value || dr.attributes))
const dr_active = computed(() => query_props.value.tensors.length > 0 || use_attribute_dr.value)
const color_options = computed(() => query_props.value.attributes.map((p) => ({ id: propColumn(p), label: p.link?.label ?? propColumn(p) })))
/** the node owning the most of the props (the first node of a tie or without props) */
const pointSubject = (props: QueryProp[]): SubjectNode | null => {
    let best: SubjectNode | null = null
    let most = -1
    for (const node of store.nodes) {
        const owned = (node.subqueries || []).filter((sq) => props.includes(sq as QueryProp)).length
        if (owned > most) {
            best = node
            most = owned
        }
    }
    return best
}

// --- clusters of the projection (ClusterDialog) ---
const apply_change = inject(APPLY_CLUSTER_CHANGE, null)
// the clusters drawn per query and projection, restored when the dialog is opened again
const cluster_memory = reactive(new Map<string, ClusterAssignment>())
const cluster = reactive({
    open: false,
    points: [] as ClusterPoint[],
    // rows of the projection without coordinates
    left_out: 0,
    // why the knowledge graph cannot be searched (subject null)
    note: null as string | null,
    subject: null as SubjectNode | null,
    graph: null as EditorQueryGraph | null,
    key: '',
})
/** result column of a node's variable */
const nodeColumn = (node: SubjectNode) => node.outputId().replace('?', '')
/**
 * What a point of the projection is: in a plain query an instance of the subject owning the
 * plotted props (its column); in an aggregate query a group, identified by the grouped
 * columns (not grouped nodes hold aggregates there, e.g. COUNT DISTINCT, which are no
 * instances). Groups are instances only when a single node is grouped by: the knowledge graph
 * can be searched for clusters of them; otherwise (properties grouped, several nodes) not.
 */
const pointIdentity = (props: QueryProp[]): { subject: SubjectNode | null, columns: string[], note: string | null } => {
    if (!store.hasAggregation()) {
        const subject = pointSubject(props)
        return { subject, columns: subject ? [nodeColumn(subject)] : [], note: null }
    }
    const grouped_nodes = store.nodes.filter((node) => node.group_by)
    const grouped_props = store.nodes.flatMap((node) => node.subqueries || [])
        .filter((sq) => sq != null && sq.aggregatable && sq.group_by)
    const columns = [...grouped_nodes.map(nodeColumn), ...grouped_props.map((sq) => sq.propVar().replace('?', ''))]
    if (grouped_nodes.length == 1 && grouped_props.length == 0) {
        return { subject: grouped_nodes[0], columns, note: null }
    }
    const grouped = [...grouped_nodes.map((n) => n.label), ...grouped_props.map((sq) => sq.link?.label ?? '?')]
    return {
        subject: null, columns,
        note: grouped.length
            ? `The points are groups of ${grouped.join(', ')}, no instances of one subject: the knowledge graph cannot be searched for them.`
            : 'The points are aggregates without groups: the knowledge graph cannot be searched for them.',
    }
}
/**
 * Every plotted row becomes a point (rows of the same instance, e.g. one per tensor, too);
 * rows without coordinates (missing tensors) are counted as left out.
 */
const setClusterPoints = (rows: Record<string, any>[], props: QueryProp[], analyzed: AnalyzedProp[], key: string) => {
    const identity = pointIdentity(props)
    cluster.subject = identity.subject
    cluster.note = identity.note
    cluster.key = key
    const hover_props = analyzed.filter((p) => p.prop_type != AnalyzedPropType.VECTOR)
    const occurrences = new Map<string, number>()
    const points: ClusterPoint[] = []
    let left_out = 0
    rows.forEach((row, i) => {
        if (!Array.isArray(row.dim_reduced)) {
            left_out++
            return
        }
        const values = identity.columns.map((column) => row[column]).filter((v) => v != null)
        const name = values.length ? values.map((v) => readableName(String(v))).join(' · ') : `row ${i + 1}`
        // stable ids across reloads of the same query (for the remembered clusters)
        const base = values.length ? values.map(String).join('|') : `row:${i}`
        const n = occurrences.get(base) ?? 0
        occurrences.set(base, n + 1)
        const instance = identity.subject ? row[nodeColumn(identity.subject)] : null
        points.push({
            id: `${base}#${n}`,
            instance: instance != null ? String(instance) : null,
            x: row.dim_reduced[0], y: row.dim_reduced[1],
            text: `<b>${name}</b><br>${hoverText(row, hover_props)}`,
        })
    })
    cluster.points = points
    cluster.left_out = left_out
}
const openClusters = () => {
    cluster.graph = toQueryGraph(store, { payloads: false })
    cluster.open = true
}
const applyClusterRule = (change: GraphChange, details: GraphDetails) => {
    apply_change?.(change, details)
    // the query changes: the points of the dialog are outdated
    cluster.open = false
}

/** the last projection's inputs, so a new colour does not recompute it */
let last_projection: { analyzed: AnalyzedProp[], rows: Record<string, any>[], query: string, attributes: boolean } | null = null
const sizeOptions = (options: Plotly.Layout) => {
    const rect = stage_ref.value?.getBoundingClientRect()
    if (rect && rect.width > 0 && rect.height > 0) {
        options.width = Math.floor(rect.width)
        options.height = Math.max(200, Math.floor(rect.height - DOWNLOAD_ROW))
        // Plotly's default margins (80/100 px) waste the panel; axis titles and labels get
        // their room by automargin
        options.margin = { l: 48, r: 16, b: 40, t: options.title?.text ? 40 : 16, pad: 2 }
        options.xaxis = { ...(options.xaxis ?? {}), automargin: true }
        options.yaxis = { ...(options.yaxis ?? {}), automargin: true }
    } else {
        options.width = 800
        options.height = 600
    }
}
/** cell of a result row as the table projection takes it (numbers stay numbers) */
const tableCell = (value: unknown): string | number | boolean | null => {
    if (value == null || value === '') {
        return null
    }
    if (typeof value == 'number' || typeof value == 'boolean') {
        return value
    }
    if (Array.isArray(value)) {
        return tableCell(value[0])
    }
    return String(value)
}
/**
 * The projection of the result rows by their attribute columns (one value per cell): the
 * groups of an aggregate query (its aggregates and counted nodes as features), or the rows of
 * a plain one when the values could not be fetched per instance.
 */
const loadTablePlot = async (query_limitless: string, attrs: QueryProp[], fallback: string | null = null) => {
    const counted = query_props.value.counted
    const columns = [
        ...attrs.map((p) => ({ column: propColumn(p), label: p.link?.label ?? propColumn(p) })),
        ...counted.map((node) => ({ column: nodeColumn(node), label: `${node.label} (${store.nodeAggregate(node)})` })),
    ]
    const rows = (await fetchRows(query_limitless)).current
    const response = await api.search.dimReduceTableSearchDimReduceTablePost({
        values: rows.map((row) => columns.map((c) => tableCell(row[c.column]))),
        algorithm: dr.method,
    })
    const coords = response.data.coords
    const plotted = rows.map((row, i) => ({ ...row, dim_reduced: coords[i] ?? null }))
    const current = plotted.filter((row) => row.dim_reduced != null)
    result_set.value = current
    const analyzed = attrs.map((p) => analyzeProps(p, current))
    last_projection = { analyzed, rows: current, query: query_limitless, attributes: true }
    const { trace, chart_options: options } = buildEmbeddingPlotData(analyzed, current, query_limitless, store,
        { attributes: true, method: dr.method, color_id: dr.color_id })
    sizeOptions(options)
    ui_data.chart_mode = ChartMode.DIM_REDUCED
    chart_options.value = options
    chart_data.value = [trace]
    diff_options.plot_cache.set(query_limitless, {
        results: current, chart_mode: ChartMode.DIM_REDUCED, chart_options: options, traces: [trace],
        store: jsonClone(store), analyzed_props: analyzed,
    })
    const unused = columns.filter((_, j) => !response.data.used[j]).map((c) => c.label)
    const without = rows.length - current.length
    ui_data.message = current.length == 0
        ? 'No row has values of the attributes'
        : [
            fallback ?? '',
            unused.length ? `Left out (no values or no variation): ${unused.join(', ')}` : '',
            without ? `${without} rows without any value not shown` : '',
            diff ? 'Projected without the previous query' : '',
        ].filter((m) => m).join(' · ')
    setClusterPoints(plotted, attrs, analyzed, `${query_limitless}|table|${dr.method}`)
}
/** the projection of the selected attributes, one point per instance of their subject */
const loadAttributePlot = async (query_limitless: string, attrs: QueryProp[]) => {
    if (store.hasAggregation()) {
        return loadTablePlot(query_limitless, attrs)
    }
    const subject = pointSubject(attrs)
    if (!subject) {
        throw new Error('No subject of the attributes')
    }
    const subject_column = subject.outputId().replace('?', '')
    const compare = diff ? [{ graph: toQueryGraph(diff.left as NodeLinkRepository, { payloads: false }), subject_id: subject.internal_id }] : []
    let response
    try {
        response = await api.search.dimReduceAttributesSearchDimReduceAttributesPost({
            graph: toQueryGraph(store, { payloads: false }),
            subject_id: subject.internal_id,
            features: attrs.map((p) => String(p.id)),
            algorithm: dr.method,
            compare,
        })
    } catch (error: any) {
        // e.g. a timeout of the per-instance values: the result rows (first value of each) instead
        console.error('Per-instance attribute projection failed, projecting the rows', error)
        const reason = error?.response?.data?.detail ?? error?.message ?? String(error)
        return loadTablePlot(query_limitless, attrs, `Projected the result rows (per-instance values failed: ${reason})`)
    }
    const rows = response.data.points.map((point) => {
        const row: Record<string, any> = { [subject_column]: point.instance, dim_reduced: point.dim_reduced, query_index: point.query_index }
        for (const p of attrs) {
            row[propColumn(p)] = point.values[String(p.id)] ?? null
        }
        return row
    })
    const current = rows.filter((r) => r.query_index == 0)
    const previous = rows.filter((r) => r.query_index == 1)
    result_set.value = current
    const analyzed = attrs.map((p) => analyzeProps(p, current))
    last_projection = { analyzed, rows: current, query: query_limitless, attributes: true }
    const { trace, chart_options: options } = buildEmbeddingPlotData(analyzed, current, query_limitless, store,
        { attributes: true, method: dr.method, color_id: dr.color_id })
    sizeOptions(options)
    ui_data.chart_mode = ChartMode.DIM_REDUCED
    chart_options.value = options
    chart_data.value = [trace]
    diff_options.plot_cache.set(query_limitless, {
        results: current, chart_mode: ChartMode.DIM_REDUCED, chart_options: options, traces: [trace],
        store: jsonClone(store), analyzed_props: analyzed,
    })
    const unused = response.data.features.filter((f) => !f.used).map((f) => f.label)
    const truncated = response.data.features.filter((f) => f.truncated).map((f) => f.label)
    ui_data.message = current.length == 0
        ? 'No instance has values of the attributes'
        : [
            unused.length ? `Left out (no values or no variation): ${unused.join(', ')}` : '',
            truncated.length ? `Values cut off at the row cap (some instances lack them): ${truncated.join(', ')}` : '',
        ].filter((m) => m).join(' · ')
    if (diff) {
        if (previous.length) {
            const combined = buildEmbeddingDiffTraces(analyzed, previous, current, options)
            chart_data.value = combined.traces
            chart_options.value = combined.chart_options
        } else {
            ui_data.message = "The previous query has no comparable attributes, no diff added..."
        }
    }
    setClusterPoints(current, attrs, analyzed, `${query_limitless}|attributes|${dr.method}`)
}
/** a new colour: the last projection's traces again (the difference view keeps its colours) */
const recolor = () => {
    if (!last_projection || diff || ui_data.chart_mode != ChartMode.DIM_REDUCED) {
        return
    }
    const { analyzed, rows, query, attributes } = last_projection
    const { trace, chart_options: options } = buildEmbeddingPlotData(analyzed, rows, query, store,
        { attributes, method: dr.method, color_id: dr.color_id })
    sizeOptions(options)
    chart_options.value = options
    chart_data.value = [trace]
}
/**
 * Rows of the current query and, in a difference view, of the previous one. With tensor
 * properties both queries are reduced to 2D in one fit (dim-reduce with `compare`), so the
 * previous points are recomputed together with the current ones and lie in the same space.
 */
const fetchRows = async (query_limitless: string) => {
    const vector_props = tensorProps(store)
    if (vector_props.length == 0) {
        const data = await api.sparql.sparqlQuerySparqlPost({ query: query_limitless })
        return { current: data.data as Record<string, any>[], previous: null as Record<string, any>[] | null }
    }
    const request = { query: query_limitless, target_properties: vector_props.map(propColumn), algorithm: dr.method }
    const previous_props = diff ? tensorProps(diff.left) : []
    if (diff && previous_props.length > 0) {
        try {
            const data = await api.search.dimReduceSearchDimReducePost({
                ...request,
                compare: [{
                    query: diff.left.generateQuery(null, null, false),
                    target_properties: previous_props.map(propColumn),
                }],
            })
            const rows = data.data as Record<string, any>[]
            return {
                current: rows.filter((r) => r.query_index == 0),
                previous: rows.filter((r) => r.query_index == 1),
            }
        } catch (e) {
            // e.g. tensors of different sizes: only the current query
            console.error('Joint dimensionality reduction failed', e)
        }
    }
    const data = await api.search.dimReduceSearchDimReducePost(request)
    return { current: data.data as Record<string, any>[], previous: null as Record<string, any>[] | null }
}
/** the traces of the rows: a projection of tensors (with the chosen method and colour) or a chart */
const mode_of_tensors = (analyzed_props: AnalyzedProp[], query_limitless: string) => {
    if (analyzed_props.some((p) => p.prop_type == AnalyzedPropType.VECTOR)) {
        return buildEmbeddingPlotData(analyzed_props, result_set.value, query_limitless, store,
            { method: dr.method, color_id: dr.color_id })
    }
    return buildChartTraces(analyzed_props, result_set.value, query_limitless, store)
}
const loadData = async () => {
    ui_data.loading = true
    let query_limitless = store.generateQuery(null, null, false);
    ui_data.message = "Loading data..."
    last_projection = null
    cluster.points = []
    if (use_attribute_dr.value) {
        try {
            await loadAttributePlot(query_limitless, query_props.value.attributes)
        } catch (error: any) {
            console.error('Attribute projection failed', error)
            chart_data.value = []
            ui_data.message = error?.response?.data?.detail ?? error?.message ?? String(error)
        }
        ui_data.loading = false
        return
    }
    const rows = await fetchRows(query_limitless)
    const tensor_ids = new Set(tensorProps(store).map((p) => p.id))
    result_set.value = rows.current
    let props_of_interest = store.nodes
        .map((node) => node.subqueries
            .filter((subquery) => subquery.constraint_type == SubQueryType.QUERY_PROP))
        .flat() as QueryProp[]
    let analyzed_props = props_of_interest.map(p => analyzeProps(p, result_set.value, tensor_ids.has(p.id)))
    console.log('Analyzed props', analyzed_props, result_set.value)
    try {
        let {
            chart_mode: mode,
            chart_options: options,
            trace
        } = mode_of_tensors(analyzed_props, query_limitless)
        sizeOptions(options)
        if (mode == ChartMode.DIM_REDUCED) {
            last_projection = { analyzed: analyzed_props, rows: rows.current, query: query_limitless, attributes: false }
            const tensors = tensorProps(store)
            setClusterPoints(rows.current, tensors.slice(0, 1), analyzed_props, `${query_limitless}|tensors|${dr.method}`)
        }
        ui_data.chart_mode = mode
        chart_options.value = options as Plotly.Layout
        chart_data.value = [trace]
        ui_data.message = ""
        console.log("setting cache for", query_limitless)
        let new_cache_entry = {
            results: rows.current,
            chart_mode: mode,
            chart_options: options,
            traces: [trace],
            store: jsonClone(store),
            analyzed_props
        }
        diff_options.plot_cache.set(query_limitless, new_cache_entry)
        if (diff && mode == ChartMode.DIM_REDUCED) {
            // the previous coordinates are only comparable from the joint reduction, not from the cache
            if (rows.previous) {
                const combined = buildEmbeddingDiffTraces(analyzed_props, rows.previous, rows.current, options as Plotly.Layout)
                chart_data.value = combined.traces
                chart_options.value = combined.chart_options
                ui_data.message = null
            } else {
                ui_data.message = "The previous query has no comparable tensors, no diff added..."
            }
        } else if (diff) {
            let old_query = diff.left.generateQuery(null, null, false)
            console.log('Diff enabled, loading cache for', old_query)
            let cache_result = diff_options.plot_cache.get(old_query)
            if (cache_result) {
                console.log('Diff enabled, found cache results', cache_result)
                if (cache_result.chart_mode != mode) {
                    console.log('Chart mode mismatch', cache_result.chart_mode, mode)
                    ui_data.message = "Chart mode mismatch, no diff added..."
                } else {
                    let combined_traces = combineTraces([cache_result, new_cache_entry])
                    console.log('Combined traces', combined_traces)
                    let cached_trace = combined_traces.traces[0]
                    let new_trace = combined_traces.traces[1]
                    new_trace.name = "Current"
                    if ((new_trace as Plotly.ScatterData).marker) {
                        (new_trace as Plotly.ScatterData).marker.opacity = 0.5
                    }
                    cached_trace.name = "Previous"
                    if ((cached_trace as Plotly.ScatterData).marker) {
                        (cached_trace as Plotly.ScatterData).marker.color = "red";
                        (cached_trace as Plotly.ScatterData).marker.opacity = 0.5
                    }
                    chart_data.value = [cached_trace, new_trace]
                    chart_options.value = combined_traces.chart_options
                    ui_data.chart_mode = combined_traces.chart_mode
                    ui_data.message = null
                }
            } else {
                ui_data.message = "No diff data found for this query"
            }
        }
    } catch (error) {
        console.error('Error analyzing props', error)
        chart_data.value = []
        ui_data.message = error.message
    }
    ui_data.loading = false
}
const initDownloadData = () => {
    let cache_result = diff_options.plot_cache.get(store.generateQuery(null, null, false))
    if (cache_result) {
        let old_cache_result = null
        if (diff) {
            old_cache_result = diff_options.plot_cache.get(diff.left.generateQuery(null, null, false))
        }
        downloadDataAsCSV(cache_result, old_cache_result)
    }
}

onMounted(() => {
    if (plot_container.value) {
        resize_observer?.observe(plot_container.value)
        measureContainer()
    }
    loadData().catch((e) => {
        console.error(e)
        ui_data.message = "Error loading data: " + e.message
        chart_data.value = []
        ui_data.loading = false
    })
})
watch(() => [query_string, refresh], () => {
    loadData().catch((e) => {
        console.error(e)
        ui_data.message = "Error loading data: " + e.message
        chart_data.value = []
        ui_data.loading = false
    })
})
watch(() => [dr.method, use_attribute_dr.value], () => {
    if (dr_active.value || last_projection) {
        loadData().catch((e) => {
            console.error(e)
            ui_data.message = "Error loading data: " + e.message
        chart_data.value = []
            ui_data.loading = false
        })
    }
})
watch(() => dr.color_id, () => recolor())
watch(() => diff, () => {
    if (!diff && ui_data.chart_mode == ChartMode.DIM_REDUCED && chart_data.value.length > 1) {
        // back to the current query's trace, coloured by its property again
        const entry = diff_options.plot_cache.get(store.generateQuery(null, null, false))
        if (entry) {
            chart_data.value = [...entry.traces]
            chart_options.value = entry.chart_options
            return
        }
    }
    if (!diff && chart_data.value.length > 1) {
        chart_data.value.splice(0, chart_data.value.length - 1)
        let current_trace = chart_data.value[0] as TraceData
        current_trace.name = "Current"
        if ((current_trace as Plotly.ScatterData).marker) {
            (current_trace as Plotly.ScatterData).opacity = 1
        }
    }

}, { immediate: true })

</script>
<style lang="scss" scoped>
.result_plot_wrapper {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    height: 100%;
    width: 100%;
    min-height: 0;
    padding: var(--space-2);
    box-sizing: border-box;
}

/* paper figures: the plot fills the panel exactly (measured, see shown_layout) */
.result_plot_figure {
    padding: 0;
    gap: 0;
}

.result_plot_toolbar {
    flex: 0 0 auto;
    flex-wrap: wrap;
    gap: var(--space-1) var(--space-2);
    padding-bottom: var(--space-1);
    border-bottom: 1px solid var(--c-border);
    font-size: var(--fs-sm);
}

.result_plot_field {
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
}

.result_plot_field select {
    padding: 1px var(--space-1);
}

.result_plot_stage {
    flex: 1 1 auto;
    min-height: 0;
    min-width: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    overflow: hidden;
}

.result_plot_container {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: var(--space-1);
    max-width: 100%;
    max-height: 100%;
}

/* the legend is placed over the plot area (PlotLegend) */
.result_plot_canvas {
    position: relative;
    max-width: 100%;
}

.result_plot_message {
    flex: 0 0 auto;
    text-align: center;
}

/* nothing plotted: the message stands in the middle of the panel */
.result_plot_message_only {
    flex: 1 1 auto;
    display: flex;
    align-items: center;
    justify-content: center;
}
</style>
