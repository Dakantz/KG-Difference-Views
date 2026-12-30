<!--
    Legend of a projection (dim-reduced view): the colours of a discrete property (swatches with
    their point counts, the most frequent first, capped), of a continuous one (the colour map from
    its smallest to its largest value) or of the queries in the difference view. Its colours come
    from the traces (projectionLegend()), so it cannot disagree with them. It sits in the corner of
    the plot area that covers the fewest points, over the plot (part of the figure exports).
-->
<template>
    <div ref="box" class="plot_legend" :class="{ plot_legend_collapsed: collapsed }" :style="placement"
        role="group" :aria-label="legend.title ? `Legend: ${legend.title}` : 'Legend'">
        <div v-if="legend.title || collapsible" class="plot_legend_title">
            <span class="plot_legend_title_text" :title="legend.title">{{ legend.title || 'Legend' }}</span>
            <button v-if="collapsible" type="button" class="plot_legend_toggle"
                :title="collapsed ? 'Show the legend' : 'Hide the legend'" @click="collapsed = !collapsed">
                <OnsetIcon :icon="collapsed ? 'mdi-chevron-down' : 'mdi-chevron-up'"></OnsetIcon>
            </button>
        </div>
        <template v-if="!collapsed">
            <template v-if="legend.kind == 'categories'">
                <div v-for="(entry, i) in shown_entries" :key="`${i}:${entry.label}`" class="plot_legend_row">
                    <span class="plot_legend_swatch" :style="{ background: entry.color, opacity: entry.opacity ?? 1 }"></span>
                    <span class="plot_legend_label" :title="entry.label">{{ entry.label }}</span>
                    <span class="plot_legend_count">{{ entry.count }}</span>
                </div>
                <div v-if="hidden_entries.length" class="plot_legend_more" :title="hidden_entries.map((e) => `${e.label} (${e.count})`).join('\n')">
                    +{{ hidden_entries.length }} more
                </div>
            </template>
            <template v-else>
                <div class="plot_legend_gradient" :style="{ background: `linear-gradient(to right, ${legend.colors.join(', ')})` }"></div>
                <div class="plot_legend_range">
                    <span>{{ legend.min }}</span>
                    <span v-if="legend.max != legend.min">{{ legend.max }}</span>
                </div>
                <div v-if="legend.missing" class="plot_legend_row">
                    <span class="plot_legend_swatch" :style="{ background: MISSING_COLOR }"></span>
                    <span class="plot_legend_label">no value</span>
                    <span class="plot_legend_count">{{ legend.missing }}</span>
                </div>
            </template>
        </template>
    </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import OnsetIcon from '@/components/ui/OnsetIcon.vue'
import { MISSING_COLOR, type LegendEntry, type ProjectionLegend } from '@/utils/result-plot/plot-embedding-builder'

const props = defineProps<{
    legend: ProjectionLegend
    /** the positioned element holding the legend and the Plotly graph it is placed over */
    host: HTMLElement | null
    /** with a button that folds it to its title (the interactive view) */
    collapsible?: boolean
    /** categories listed before "+N more" */
    max_entries?: number
}>()

const collapsed = ref(false)
const box = ref<HTMLDivElement | null>(null)
const max_entries = computed(() => props.max_entries ?? 8)
// the cap only hides entries when it saves more than one row
const shown_entries = computed<LegendEntry[]>(() => {
    if (props.legend.kind != 'categories') {
        return []
    }
    const entries = props.legend.entries.filter((e) => e.count > 0)
    return entries.length <= max_entries.value + 1 ? entries : entries.slice(0, max_entries.value)
})
const hidden_entries = computed<LegendEntry[]>(() => props.legend.kind == 'categories'
    ? props.legend.entries.filter((e) => e.count > 0).slice(shown_entries.value.length)
    : [])

// --- placement: the corner of the plot area covering the fewest points ---
/** the parts of Plotly's internal layout used here (gd._fullLayout) */
interface PlotlyAxis { _offset: number, c2p: (value: number) => number }
interface PlotlyGraph extends HTMLElement {
    _fullLayout?: { _size: { l: number, t: number, w: number, h: number }, xaxis?: PlotlyAxis, yaxis?: PlotlyAxis }
    data?: { x?: number[], y?: number[], visible?: boolean | string }[]
}
const INSET = 6
const placement = ref<Record<string, string>>({ visibility: 'hidden' })
const place = () => {
    const gd = props.host?.querySelector<PlotlyGraph>('.js-plotly-plot')
    const layout = gd?._fullLayout
    const element = box.value
    if (!gd || !layout?._size || !element) {
        return
    }
    const { l, t, w, h } = layout._size
    const width = element.offsetWidth
    const height = element.offsetHeight
    const points: [number, number][] = []
    const { xaxis, yaxis } = layout
    if (xaxis && yaxis) {
        for (const trace of gd.data ?? []) {
            if (trace.visible === false || !trace.x || !trace.y) {
                continue
            }
            trace.x.forEach((x, i) => points.push([xaxis._offset + xaxis.c2p(x), yaxis._offset + yaxis.c2p(trace.y![i])]))
        }
    }
    // top right first (where legends usually are), then the others; the first with the fewest points
    const corners = [[1, 0], [0, 0], [1, 1], [0, 1]].map(([right, bottom]) => ({
        left: right ? l + w - INSET - width : l + INSET,
        top: bottom ? t + h - INSET - height : t + INSET,
    }))
    const covered = (c: { left: number, top: number }) => points.filter(([x, y]) =>
        x >= c.left - INSET && x <= c.left + width + INSET && y >= c.top - INSET && y <= c.top + height + INSET).length
    let best = corners[0]
    let fewest = covered(best)
    for (const corner of corners.slice(1)) {
        const n = covered(corner)
        if (n < fewest) {
            best = corner
            fewest = n
        }
    }
    // relative to the host (the offset parent of both)
    placement.value = {
        left: `${Math.max(0, gd.offsetLeft + best.left)}px`,
        top: `${Math.max(0, gd.offsetTop + best.top)}px`,
    }
}
// Plotly redraws (new data, automargin, resizes) change the host's subtree (the legend's own moves
// only change its style, not observed); its size changes with its entries and when it is folded
let frame = 0
const schedule = () => {
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(place)
}
const mutations = new MutationObserver(schedule)
const resizes = typeof ResizeObserver != 'undefined' ? new ResizeObserver(schedule) : null
watch(() => props.host, (host) => {
    mutations.disconnect()
    if (host) {
        mutations.observe(host, { childList: true, subtree: true, attributes: true, attributeFilter: ['width', 'height', 'transform'] })
    }
    schedule()
}, { immediate: true })
watch(box, (element, old) => {
    if (old) {
        resizes?.unobserve(old)
    }
    if (element) {
        resizes?.observe(element)
    }
})
watch(() => props.legend, schedule)
onBeforeUnmount(() => {
    cancelAnimationFrame(frame)
    mutations.disconnect()
    resizes?.disconnect()
})
</script>
<style scoped>
/* Plotly's font, so the legend reads as part of the chart (also at print size) */
.plot_legend {
    position: absolute;
    z-index: 1;
    max-width: 180px;
    padding: 3px 6px 4px;
    box-sizing: border-box;
    font-family: "Open Sans", verdana, arial, sans-serif;
    font-size: 11px;
    line-height: 1.35;
    color: #444;
    background: rgba(255, 255, 255, 0.85);
    border: 1px solid var(--c-border);
    border-radius: var(--radius);
    pointer-events: auto;
}

.plot_legend_title {
    display: flex;
    align-items: center;
    gap: 4px;
    font-weight: 600;
}

.plot_legend_title_text {
    flex: 1 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.plot_legend_toggle {
    flex: 0 0 auto;
    padding: 0;
    border: none;
    background: none;
    color: inherit;
    line-height: 1;
    cursor: pointer;
    opacity: 0.7;
}

.plot_legend_toggle:hover {
    opacity: 1;
}

.plot_legend_row {
    display: flex;
    align-items: center;
    gap: 5px;
}

/* the markers are circles of 8px */
.plot_legend_swatch {
    flex: 0 0 auto;
    width: 8px;
    height: 8px;
    border-radius: 50%;
}

.plot_legend_label {
    flex: 1 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.plot_legend_count {
    flex: 0 0 auto;
    padding-left: 4px;
    font-variant-numeric: tabular-nums;
    opacity: 0.65;
}

.plot_legend_more {
    opacity: 0.65;
    font-style: italic;
}

.plot_legend_gradient {
    width: 120px;
    height: 8px;
    margin-top: 2px;
}

.plot_legend_range {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    font-variant-numeric: tabular-nums;
}
</style>
