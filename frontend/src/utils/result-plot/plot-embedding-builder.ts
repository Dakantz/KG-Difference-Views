import { type Subject } from "@/api/client.ts/Api";
import { colormaps_d3 } from "../colormaps";
import type { BuildTrace, TraceData } from "./plot-builder";
import type { PlotCacheEntry } from "./plot-cache";
import { ChartMode, PropSpecificType, PropType, type AnalyzedProp } from "./plot-types";
import { dateTime, formatDate, isMissing, parseNumber } from "../dates";
import { readableName } from "../sparql/querymapper";
import * as d3 from "d3";
import type { Link, SubjectNode } from "../sparql/representation";
import type { NodeLinkRepository } from "../sparql/store";
import { api } from "@/utils/api"
import type { ScatterData } from "plotly.js-dist";
import * as Plotly from "plotly.js-dist";
const hasCoordinates = (row: Record<string, any>) => Array.isArray(row["dim_reduced"])
export const hoverText = (row: Record<string, any>, props: AnalyzedProp[]) =>
    props.map(p => `${p.prop.link.label}: ${row[p.query_id]}\n`).join("<br>")

/** Colour of the points without a value of the colour property (or none of its type) */
export const MISSING_COLOR = "gray"
const COLOR_MAP = colormaps_d3["Roma"]
/** Stops of the colour map drawn in a gradient legend */
const GRADIENT_STOPS = 11

export interface LegendEntry {
    label: string
    color: string
    /** points of the entry */
    count: number
    opacity?: number
}
/**
 * What the colours of a projection mean: categories (a discrete property, or the queries of the
 * difference view) or a colour map from ``min`` to ``max`` (a continuous property).
 */
export type ProjectionLegend =
    | { kind: "categories", title: string, entries: LegendEntry[] }
    | { kind: "gradient", title: string, colors: string[], min: string, max: string, missing: number }

const formatNumber = (value: number) => String(parseFloat(value.toPrecision(4)))

/**
 * The colours of the rows by ``prop`` (discrete: a point of the colour map per value, continuous:
 * the colour map from the smallest to the largest value) and their legend, from the same scale.
 */
function pointColors(prop: AnalyzedProp, rows: Record<string, any>[]): { colors: string[], legend: ProjectionLegend } {
    const title = prop.prop.link?.label ?? prop.query_id
    const raw = rows.map(r => r[prop.query_id])
    if (prop.prop_type == PropType.DISCRETE) {
        const counts = new Map<string, number>()
        for (const value of raw) {
            if (!isMissing(value)) {
                counts.set(String(value), (counts.get(String(value)) ?? 0) + 1)
            }
        }
        const scale = d3.scalePoint<string>(Array.from(counts.keys()), [0, 1])
        const colorOf = (value: string) => COLOR_MAP(scale(value)!)
        const missing = raw.filter(isMissing).length
        const entries = Array.from(counts, ([value, count]) => ({ label: readableName(value), color: colorOf(value), count }))
            .sort((a, b) => b.count - a.count)
        if (missing) {
            entries.push({ label: "no value", color: MISSING_COLOR, count: missing })
        }
        return {
            colors: raw.map(v => isMissing(v) ? MISSING_COLOR : colorOf(String(v))),
            legend: { kind: "categories", title, entries },
        }
    }
    // dates by their timestamps ("1900-01-01" is no number)
    const is_date = prop.prop_specific_type == PropSpecificType.DATE
    const values = raw.map(v => isMissing(v) ? NaN : is_date ? dateTime(v) : (parseNumber(v) ?? NaN))
    const present = values.filter(v => !isNaN(v))
    const [min, max] = present.length ? d3.extent(present) as [number, number] : [0, 0]
    const scale = d3.scaleLinear([min, max], [0, 1])
    const format = (value: number) => is_date ? formatDate(value) : formatNumber(value)
    return {
        colors: values.map(v => isNaN(v) ? MISSING_COLOR : COLOR_MAP(scale(v))),
        legend: {
            kind: "gradient", title,
            colors: d3.range(GRADIENT_STOPS).map(i => COLOR_MAP(i / (GRADIENT_STOPS - 1))),
            min: format(min), max: format(max),
            missing: values.length - present.length,
        },
    }
}

/**
 * The legend of a projection's traces: of the colour property (buildEmbeddingPlotData's trace) or,
 * in the difference view, of the queries (buildEmbeddingDiffTraces' traces, by their markers).
 */
export function projectionLegend(traces: TraceData[]): ProjectionLegend | null {
    const scatters = traces as Partial<ScatterData>[]
    if (scatters.length == 1) {
        return (scatters[0].meta as { legend?: ProjectionLegend } | undefined)?.legend ?? null
    }
    const entries = scatters.map(t => ({
        label: String(t.name ?? ""),
        color: String(t.marker?.color ?? MISSING_COLOR),
        count: (t.x as unknown[] | undefined)?.length ?? 0,
        opacity: t.marker?.opacity as number | undefined,
    }))
    return entries.length ? { kind: "categories", title: "Query", entries } : null
}

/**
 * Scatter plot of the 2D coordinates (`dim_reduced`) of the rows, coloured by a discrete or
 * continuous property: by default the first one, `color_id` (a query_id, '' for none) picks it.
 * `attributes`: the coordinates are a projection of the (non-tensor) properties themselves,
 * `method` the reduction's name for the title.
 */
export function buildEmbeddingPlotData(analyzed_props: AnalyzedProp[], result_set: Record<string, any>[], query_limitless: string, store: NodeLinkRepository<SubjectNode, Link<Subject>>,
    options: { attributes?: boolean, method?: string, color_id?: string | null } = {}): BuildTrace {
    let vector_props = analyzed_props.filter(p => p.prop_type == PropType.VECTOR)
    if (vector_props.length == 0 && !options.attributes) {
        throw new Error("No vector properties found for embedding plot")
    }
    let non_vector_props = analyzed_props.filter(p => p.prop_type != PropType.VECTOR)

    let description = options.attributes
        ? `${non_vector_props.length} attributes`
        : vector_props.map(p => p.prop.link.label).join(" and ")
    if (options.method) {
        description += ` (${options.method.toUpperCase()})`
    }
    // rows without all their tensors have no coordinates
    result_set = result_set.filter(hasCoordinates)
    const colorable = analyzed_props.filter(p => p.prop_type == PropType.DISCRETE || p.prop_type == PropType.CONTINOUS)
    const color_prop = options.color_id === undefined || options.color_id === null
        ? colorable[0]
        : colorable.find(p => p.query_id == options.color_id)
    const coloring = color_prop ? pointColors(color_prop, result_set) : null

    let chart_options = {
        height: 600,
        title: {
            text: description
        },
        xaxis: {
            title: {
                text: "Dimension 1"
            },
            automargin: true,
        },
        yaxis: {
            title: {
                text: "Dimension 2"
            }
        },
    } as Plotly.Layout
    let trace = {
        x: result_set.map(r => r["dim_reduced"][0]),
        y: result_set.map(r => r["dim_reduced"][1]),
        text: result_set.map(r => hoverText(r, non_vector_props)),
        mode: 'markers',
        type: 'scatter',
        marker: { size: 8, color: coloring?.colors ?? "blue" },
        // read back by projectionLegend()
        meta: { legend: coloring?.legend ?? null },
    } as ScatterData
    return {
        trace,
        chart_mode: ChartMode.DIM_REDUCED,
        chart_options
    }

}

/**
 * Difference view of the embedding plot: the previous and the current results as two traces,
 * both with coordinates of one dimensionality reduction (dim-reduce with `compare`), so that
 * they are comparable. The rows are coloured by their query, not by a property.
 */
export function buildEmbeddingDiffTraces(analyzed_props: AnalyzedProp[], previous_rows: Record<string, any>[],
    current_rows: Record<string, any>[], chart_options: Plotly.Layout): { traces: ScatterData[], chart_options: Plotly.Layout } {
    const non_vector_props = analyzed_props.filter(p => p.prop_type != PropType.VECTOR)
    const trace = (rows: Record<string, any>[], name: string, color: string) => {
        rows = rows.filter(hasCoordinates)
        return {
            x: rows.map(r => r["dim_reduced"][0]),
            y: rows.map(r => r["dim_reduced"][1]),
            text: rows.map(r => hoverText(r, non_vector_props)),
            name,
            mode: 'markers',
            type: 'scatter',
            marker: { size: 8, color, opacity: 0.5 },
        } as ScatterData
    }
    return {
        traces: [trace(previous_rows, "Previous", "red"), trace(current_rows, "Current", "#8fa88f")],
        // the legend is PlotLegend's (projectionLegend()), not Plotly's
        chart_options: { ...chart_options, showlegend: false } as Plotly.Layout,
    }
}
