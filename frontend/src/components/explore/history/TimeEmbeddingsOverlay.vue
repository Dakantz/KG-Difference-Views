<template>
    <div class="history_view_overview" ref="history_overview_box">
        <svg class="history_overview_svg" ref="svg_ref" width="100%" height="100%">

        </svg>
    </div>
</template>
<script setup lang="ts" generic="E extends TimelineEntry">
// The time embedding curve of a history (the query builder's or the ontology builder's): its
// entries in a 2D manifold of their embeddings, connected in time order, with provenance glyphs.
import { watch, onMounted, onBeforeUnmount, ref } from 'vue'
import * as d3 from 'd3'
import { Vector2, type Vector2Like } from 'three';
import { CatmullRomSplits } from '@/utils/d3-man/CatmullRomSplits';
import { ManifoldAlg } from '@/api/client.ts/Api';
import type { TimelineEntry, TimelineHistory } from '@/utils/sparql/timeline';
import {
    groupedOps, mdiGlyph, MDI_FONT_FAMILY, provenanceSummary, SOURCE_STYLES,
} from '@/utils/sparql/provenance';
const svg_ref = ref(null as SVGSVGElement | null)
const tooltip_div = ref(null as HTMLDivElement | null)
const history_overview_box = ref(null as HTMLDivElement | null)
const { history } = defineProps<{ history: TimelineHistory<E> }>()

const emit = defineEmits<{
    showTooltip: [{ position: Vector2Like, entry: E, event: MouseEvent }],
    showInChat: [string[]],
}>()

// colours of the op glyphs by direction (the colour-blind mode overrides the variables)
const OP_COLOURS = {
    add: 'var(--c-link-added)',
    remove: 'var(--c-link-removed)',
    change: 'var(--c-constraint)',
}
const MAX_OP_GLYPHS = 4

function updateSvgSize() {
    const rect = history_overview_box.value?.getBoundingClientRect();
    if (svg_ref.value && rect) {
        svg_ref.value.setAttribute("width", `${rect.width}px`)
        svg_ref.value.setAttribute("height", `${rect.height}px`)
    }
    return rect;
}
const PADDING = 20
type Embedding = { v: Vector2, entry: E }
// the last embedding of the history, drawn again on resizes (no new dim reduction)
let last_embeddings: Embedding[] | null = null
let request_id = 0

// entries fetch their embeddings asynchronously and outside Vue's reactivity (a new entry has none
// yet when the history changes): while some are missing, the embedding is computed again
const PENDING_RETRY_MS = 500
const PENDING_MAX_RETRIES = 20
let retry_timer: ReturnType<typeof setTimeout> | null = null

/** Embeds the history entries in 2D (backend dim reduction) and draws them. */
async function recomputeEmbeddings(retries: number = PENDING_MAX_RETRIES) {
    const id = ++request_id
    if (retry_timer) {
        clearTimeout(retry_timer)
        retry_timer = null
    }
    try {
        const embeddings = await history.dimReduceEmbeddings(2, ManifoldAlg.Smacof)
        if (id != request_id) {
            return
        }
        last_embeddings = embeddings
        draw()
        if (retries > 0 && history.entries.some((e) => e.embedding === null)) {
            retry_timer = setTimeout(() => recomputeEmbeddings(retries - 1), PENDING_RETRY_MS)
        }
    } catch (e) {
        console.error(e)
    }
}

/**
 * Draws the last embedding at the current size. Nothing while the overview has no size (mounted
 * hidden, e.g. the closed history overlay); the resize observer draws it once it is shown.
 */
function draw() {
    const rect = updateSvgSize()
    const embeddings = last_embeddings
    if (!embeddings || !rect || rect.width == 0 || rect.height == 0) {
        return
    }
    {

        const embeddings_mapped = embeddings.map((emb) => {
            return {
                ...emb,
                r: 5 + Math.log(history.entrySize(emb.entry) + 1) * 3,
            }
        })
        //normalize embeddings to [0,1] and scale to fit in svg
        const xExtent = d3.extent(embeddings, (d) => d.v.x);
        const yExtent = d3.extent(embeddings, (d) => d.v.y);
        const xScale = d3.scaleLinear()
            .domain([xExtent[0] || 0, xExtent[1] || 1])
            .range([PADDING, (rect?.width || 100) - PADDING]);
        const yScale = d3.scaleLinear()
            .domain([yExtent[0] || 0, yExtent[1] || 1])
            .range([PADDING, (rect?.height || 100) - PADDING]);
        if (svg_ref.value) {
            const root_element = d3.select(svg_ref.value)
            root_element.selectAll("g").remove();
            const root_g = root_element.append("g");
            // connect circles with lines in order of history entries
            // split lines into segments with colors for addition/removal
            let scaled_embeddings = embeddings.map(
                emb => new Vector2(xScale(emb.v.x), yScale(emb.v.y))
            )
            let catmulSplits = new CatmullRomSplits(scaled_embeddings, 0.3);
            let splitPaths = catmulSplits.getPaths();
            for (const segment of splitPaths) {
                let entry = embeddings[segment.idx + 1].entry;
                let segment_color = "darkorange"
                let change_size = 0
                const change = history.entryChange(entry)
                if (change) {
                    change_size = change.size
                    if (change.added) {
                        segment_color = "darkgreen"
                    } else if (change.changed) {
                        segment_color = "darkred"
                    }
                }
                const segment_path = root_g.append("path")
                    .attr("d", segment.path.toString() || "")
                    .attr("stroke", segment_color)
                    .attr("stroke-width", 2 + Math.log(change_size + 1) * 2)
                    .attr("fill", "none")
                    .attr("opacity", 0.7)
                if (segment.idx === 0) {
                    segment_path.attr("marker-start", "url(#start_arrow)")

                }
            }
            const circles = root_g.selectAll("circle")
                .data(embeddings_mapped)
                .join("circle")
                .attr("cx", (d) => xScale(d.v.x))
                .attr("cy", (d) => yScale(d.v.y))
                .attr("r", (d) => {
                    return d.r
                })
                .attr("stroke", "white")
                .attr("fill", "darkgrey")
                .attr("opacity", 0.9)
                .on("mouseover", function (event: MouseEvent, d) {

                    console.log("Hovering over entry", d, embeddings_mapped)
                    const coord = new Vector2(xScale(d.v.x), yScale(d.v.y));
                    const tooltip_div_pos = new Vector2(tooltip_div.value?.clientLeft || 0, tooltip_div.value?.clientTop || 0)
                    // const offset_pos = new Vector2(150, 100)
                    // const margin_pos = new Vector2(5, 5)
                    const r_offset = new Vector2(d.r, d.r)
                    const relative_pos = coord
                        .add(tooltip_div_pos)
                        // .add(offset_pos)
                        .add(r_offset)
                    // .add(margin_pos)
                    emit("showTooltip", {
                        position: relative_pos, entry: d.entry, event: event
                    })
                })
                .on("mouseleave", function () {
                    // ui_state.tooltip.visible = false
                    // ui_state.tooltip.entry = null
                });
            circles.append("title").text((d) => provenanceSummary(d.entry.provenance))

            // provenance glyphs (mdi webfont as SVG text): a source badge at the upper right of
            // non-user entries (robot for the agent) and the op icons of the edit to the right
            const marked = embeddings_mapped.filter((d) => d.entry.provenance && d.entry.provenance.source != 'user')
            const glyphs = root_g.selectAll<SVGGElement, typeof marked[0]>("g.history_glyphs")
                .data(marked)
                .join("g")
                .attr("class", (d) => `history_glyphs history_glyphs_${d.entry.provenance.source}`)
                .attr("transform", (d) => `translate(${xScale(d.v.x)},${yScale(d.v.y)})`)
            glyphs.append("title").text((d) => provenanceSummary(d.entry.provenance))
            const BADGE_R = 6
            const badge = glyphs.append("g")
                .attr("class", "history_glyph_badge")
                .attr("transform", (d) => `translate(${d.r * 0.75},${-d.r * 0.75})`)
                .style("cursor", (d) => d.entry.provenance.chat_entry_ids?.length ? "pointer" : "default")
                .on("click", (event: MouseEvent, d) => {
                    const ids = d.entry.provenance.chat_entry_ids
                    if (ids?.length) {
                        event.stopPropagation()
                        emit("showInChat", ids)
                    }
                })
            badge.append("circle")
                .attr("r", BADGE_R)
                .attr("stroke", "white")
                .style("fill", (d) => d.entry.provenance.source == 'agent' ? "var(--c-accent)" : "var(--c-link-normal)")
            badge.append("text")
                .attr("text-anchor", "middle")
                .attr("dominant-baseline", "central")
                .style("font-family", MDI_FONT_FAMILY)
                .attr("font-size", BADGE_R * 1.6)
                .attr("fill", "white")
                .text((d) => mdiGlyph((SOURCE_STYLES[d.entry.provenance.source] ?? SOURCE_STYLES.user).icon))
            // op icons, grouped by kind; a revert shows those of the entry it went back to
            glyphs.each(function (d) {
                const prov = d.entry.provenance
                const groups = groupedOps(prov.source == 'revert' ? prov.reverted_from : prov)
                const shown = groups.slice(0, MAX_OP_GLYPHS)
                const row = d3.select(this).append("g")
                    .attr("class", "history_glyph_ops")
                    .attr("transform", `translate(${d.r * 0.75 + BADGE_R + 2},${-d.r * 0.75})`)
                    .attr("opacity", prov.source == 'revert' ? 0.6 : 1)
                // light backdrop so the icons stay readable over curves
                row.append("rect")
                    .attr("x", -1).attr("y", -7)
                    .attr("width", shown.length * 12 + (groups.length > shown.length ? 12 : 0) + 2)
                    .attr("height", 14).attr("rx", 3)
                    .attr("fill", "white").attr("opacity", shown.length ? 0.8 : 0)
                shown.forEach((group, i) => {
                    const text = row.append("text")
                        .attr("x", i * 12)
                        .attr("dominant-baseline", "central")
                        .style("font-family", MDI_FONT_FAMILY)
                        .attr("font-size", 12)
                        .style("fill", OP_COLOURS[group.style.direction])
                        .text(mdiGlyph(group.style.icon))
                    text.append("title").text(group.ops
                        .map((op) => `${group.style.label}${op.label ? `: ${op.label}` : ''}`).join("\n"))
                    if (group.ops.length > 1) {
                        row.append("text")
                            .attr("x", i * 12 + 9).attr("y", 6)
                            .attr("font-size", 7)
                            .style("fill", OP_COLOURS[group.style.direction])
                            .text(group.ops.length)
                    }
                })
                if (groups.length > shown.length) {
                    row.append("text")
                        .attr("x", shown.length * 12)
                        .attr("dominant-baseline", "central")
                        .attr("font-size", 9)
                        .attr("fill", "dimgrey")
                        .text(`+${groups.length - shown.length}`)
                }
            })
        }
    }
}

onMounted(() => {


    const markerBoxWidth = 8;
    const markerBoxHeight = 8;
    const refX = markerBoxWidth / 2;
    const refY = markerBoxHeight / 2;
    const arrowPoints = [
        [0, 0],
        [markerBoxWidth, markerBoxHeight / 2],
        [0, markerBoxHeight],
    ];

    if (svg_ref.value) {
        const root_element = d3.select(svg_ref.value)
        root_element.selectAll("defs").remove();
        root_element.append('defs')
            .append('marker')
            .attr('id', 'start_arrow')
            .attr('viewBox', [0, 0, markerBoxWidth, markerBoxHeight])
            .attr('refX', refX * 2)
            .attr('refY', refY)
            .attr('markerWidth', markerBoxWidth)
            .attr('markerHeight', markerBoxHeight)
            .attr('orient', 'auto')
            .append('path')
            .attr('d', d3.line()(arrowPoints as [number, number][]))
            .attr('class', 'starting_arrow');

    }
    recomputeEmbeddings()
    // redraw when shown (from no size) or resized; SVG elements fire no resize events
    if (history_overview_box.value) {
        let last_size = ''
        resize_observer = new ResizeObserver(([entry]) => {
            const size = `${Math.round(entry.contentRect.width)}x${Math.round(entry.contentRect.height)}`
            if (size != last_size) {
                last_size = size
                draw()
            }
        })
        resize_observer.observe(history_overview_box.value)
    }
})
let resize_observer: ResizeObserver | null = null
onBeforeUnmount(() => {
    resize_observer?.disconnect()
    if (retry_timer) {
        clearTimeout(retry_timer)
    }
    // a late response draws nothing
    request_id++
})

watch(() => history, (new_length) => {
    console.log("History entries changed, recomputing embeddings", new_length)
    recomputeEmbeddings()
}, { deep: true })

</script>
<style lang="scss">
.history_view_overview {
    display: flex;
    position: relative;
    flex-direction: column;
    align-items: center;
    justify-content: start;
    height: 100%;
    width: 100%;
}

.starting_arrow {
    fill: rgba(6, 151, 35, 0.608);
    stroke: rgba(255, 255, 255, 0.99);
}

.history_tooltip {
    position: absolute;
    background-color: rgba(255, 255, 255, 0.95);
    border: 1px solid var(--c-border);
    padding: var(--space-1);
    z-index: 100;
    box-shadow: 2px 2px 5px rgba(0, 0, 0, 0.3);

    width: 360px;
    height: 180px;
}
</style>
