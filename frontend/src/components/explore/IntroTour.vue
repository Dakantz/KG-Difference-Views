<template>
    <!-- Introduction tour of the explore view: the user picks an example query, then adds a property
         and a linked node and edge to it (the tour points at the node handle to click, or makes the edit
         on request), and the tour shows the results and the agent chat. Each step highlights the panel it
         is about (elements with a matching data-tour attribute). -->
    <Teleport to="body">
        <template v-if="introTour.open">
            <div v-if="frame.highlight" class="tour_highlight" :style="{
                left: `${frame.highlight.left}px`, top: `${frame.highlight.top}px`,
                width: `${frame.highlight.width}px`, height: `${frame.highlight.height}px`,
            }"></div>
            <div v-if="frame.handle" class="tour_handle" :style="{
                left: `${frame.handle.x}px`, top: `${frame.handle.y}px`,
            }"></div>
            <div ref="card" class="tour_card" role="dialog" aria-label="Introduction" :style="{
                left: `${frame.left}px`, top: `${frame.top}px`,
            }" @keydown.esc="closeIntroTour()" tabindex="-1">
                <header class="tour_header">
                    <OnsetIcon icon="mdi-help-circle-outline" />
                    <b>{{ step.title }}</b>
                    <span class="toolbar_spacer"></span>
                    <span class="tour_count">{{ index + 1 }} / {{ STEPS.length }}</span>
                    <OnsetBtn size="small" :toggleable="false" icon="mdi-close" title="Close the introduction"
                        @click="closeIntroTour()" />
                </header>

                <div class="tour_body">
                    <template v-if="step.id == 'pick'">
                        <p>Build SPARQL queries by drawing them as a graph: <b>nodes</b> are classes,
                            <b>edges</b> are relations between them. Pick an example question to start from:</p>
                        <ExampleQueries class="tour_examples" @select="pickExample"></ExampleQueries>
                        <p v-if="has_query" class="tour_note">Or continue with the query that is in the editor.
                            Loading an example replaces it, the old query stays in the History.</p>
                    </template>

                    <template v-else-if="step.id == 'graph'">
                        <p v-if="state.example">The editor now shows the query graph for
                            <i>“{{ state.example }}”</i>.</p>
                        <p>Hovering over a node shows its handles (shown here for
                            <b>{{ focus_label }}</b>):</p>
                        <ul>
                            <li><b>From</b> / <b>To</b> (left/right): link another class to it,</li>
                            <li><b>Constraint/Property</b> (bottom): filter it or show one of its values,</li>
                            <li><b>Specify</b> (top): narrow it to a subclass,</li>
                            <li>the top-right corner removes it.</li>
                        </ul>
                        <p class="tour_note">Drag nodes to move them, scroll to zoom. The next steps show you
                            which handle to click (or make the edit for you); Track Changes highlights the edits.</p>
                    </template>

                    <template v-else-if="step.id == 'property'">
                        <p>Properties add the values of a node to the results (e.g. a name or a date).</p>
                        <template v-if="state.actions.property.status == 'idle'">
                            <p>Click the highlighted <b>Constraint/Property</b> handle below
                                <b>{{ focus_label }}</b>, then the <OnsetIcon icon="mdi-tag" /> next to a property.
                            </p>
                            <p class="tour_note">Clicking the property itself adds a filter on it instead.</p>
                        </template>
                        <ActionStatus :action="state.actions.property" running="Adding a property…" />
                    </template>

                    <template v-else-if="step.id == 'link'">
                        <p>Relations connect the query to further classes: each one adds a node and an edge.</p>
                        <template v-if="state.actions.link.status == 'idle'">
                            <p>Click the highlighted <b>To</b> handle on the right of <b>{{ focus_label }}</b>,
                                drop the new node on empty space and choose a relation from the list.</p>
                            <p class="tour_note">Dropping it on another node only links the two. <b>From</b> on
                                the left adds a relation in the other direction.</p>
                        </template>
                        <ActionStatus :action="state.actions.link" running="Adding a related class…" />
                    </template>

                    <template v-else-if="step.id == 'results'">
                        <p>The results follow every edit of the query:</p>
                        <ul>
                            <li><b>Miniatures</b>: every result as a small graph of the matched instances,</li>
                            <li><b>Properties</b>: plots of the property values (shown once a query has
                                properties),</li>
                            <li><b>Map</b>: shown when the results have coordinates.</li>
                        </ul>
                        <p class="tour_note">The SPARQL button in the editor shows the generated query.</p>
                    </template>

                    <template v-else-if="step.id == 'agent'">
                        <p>The agent edits the same query from your instructions in natural language. Its edits
                            appear in the editor as tracked changes and in the History.</p>
                        <p v-if="!agent_online" class="tour_note">The agent is not connected right now
                            ({{ agent.state.status }}); it needs the backend's language model.</p>
                        <p>Try one of these:</p>
                        <div class="tour_prompts">
                            <OnsetBtn v-for="prompt in agent_prompts" :key="prompt" size="small" :toggleable="false"
                                icon="mdi-send-outline" :active="agent_online && !agent.state.busy"
                                class="tour_prompt" @click="askAgent(prompt)">{{ prompt }}</OnsetBtn>
                        </div>
                    </template>

                    <template v-else-if="step.id == 'done'">
                        <p>That's it. A few more things to try:</p>
                        <ul>
                            <li><b>Apply Changes</b> keeps the highlighted edits, <b>Discard</b> reverts them,</li>
                            <li><b>History</b> lists every version of the query and reverts to any of them,</li>
                            <li>the <b>Progressive</b> tab suggests constraints from the data,</li>
                            <li><b>Session</b> gives the id to reopen this query later.</li>
                        </ul>
                        <p class="tour_note">Open this introduction again with the
                            <OnsetIcon icon="mdi-help-circle-outline" /> in the top right corner.</p>
                    </template>
                </div>

                <footer class="tour_footer">
                    <OnsetBtn v-if="index == 0" size="small" :toggleable="false" @click="closeIntroTour()">Skip
                    </OnsetBtn>
                    <OnsetBtn v-else size="small" :toggleable="false" icon="mdi-chevron-left" @click="go(index - 1)">
                        Back</OnsetBtn>
                    <span class="toolbar_spacer"></span>
                    <span class="tour_dots" aria-hidden="true">
                        <span v-for="(s, i) in STEPS" :key="s.id" class="tour_dot"
                            :class="{ tour_dot_current: i == index }"></span>
                    </span>
                    <span class="toolbar_spacer"></span>
                    <OnsetBtn v-if="step_action?.status == 'idle'" size="small" :toggleable="false"
                        icon="mdi-auto-fix" title="Let the introduction make this edit" @click="doStepAction()">
                        Do it for me</OnsetBtn>
                    <OnsetBtn v-if="index < STEPS.length - 1" size="small" :toggleable="false"
                        class="onset_btn_selected" :active="can_continue" @click="go(index + 1)"
                        :title="can_continue ? '' : 'Pick an example first'">
                        {{ step.id == 'pick' ? 'Use current query' : 'Next' }}
                        <OnsetIcon icon="mdi-chevron-right" />
                    </OnsetBtn>
                    <OnsetBtn v-else size="small" :toggleable="false" class="onset_btn_selected" icon="mdi-check"
                        @click="closeIntroTour()">Done</OnsetBtn>
                </footer>
            </div>
        </template>
    </Teleport>
</template>
<script setup lang="ts">
import { computed, defineComponent, h, nextTick, onBeforeUnmount, reactive, ref, watch, type PropType } from 'vue'
import OnsetBtn from '@/components/ui/OnsetBtn.vue'
import OnsetIcon from '@/components/ui/OnsetIcon.vue'
import ExampleQueries from './ExampleQueries.vue'
import { closeIntroTour, introTour, type TourHandle } from '@/utils/introTour'
import { api } from '@/utils/api'
import { RELATION_TYPE, RETURN_TYPE } from '@/api/client.ts/Api'
import { MixedResponse, type NodeLinkRepository } from '@/utils/sparql/store'
import { Link, QueryProp, SubjectNode } from '@/utils/sparql/representation'
import { fitNode } from '@/utils/sparql/helpers'
import { placeNodes } from '@/utils/sparql/querygraph'
import type { AgentSession } from '@/utils/agent/agentSession'

type StepId = 'pick' | 'graph' | 'property' | 'link' | 'results' | 'agent' | 'done'
interface Step {
    id: StepId
    title: string
    // data-tour attribute of the highlighted element (none: the card is centred)
    target: string | null
    // where the card goes: inside the target's bottom-right corner, or left of it
    placement: 'inside' | 'left'
    // the handle of the focused editor node the step points at (undefined: no node is focused)
    handle?: TourHandle | null
}
const STEPS: Step[] = [
    { id: 'pick', title: 'Welcome', target: null, placement: 'inside' },
    { id: 'graph', title: 'The query graph', target: 'editor', placement: 'inside', handle: null },
    { id: 'property', title: 'Add a property', target: 'editor', placement: 'inside', handle: 'prop' },
    { id: 'link', title: 'Add a node and an edge', target: 'editor', placement: 'inside', handle: 'to' },
    { id: 'results', title: 'Results', target: 'results', placement: 'left' },
    { id: 'agent', title: 'Agent', target: 'agent', placement: 'left' },
    { id: 'done', title: 'Next steps', target: null, placement: 'inside' },
]

interface TourAction {
    status: 'idle' | 'running' | 'done' | 'failed'
    message: string
}

const props = defineProps<{
    store: NodeLinkRepository | null
    agent: AgentSession
}>()
const emit = defineEmits<{
    // put the example's query into the editor
    example: [value: MixedResponse]
    // start highlighting changes (before the tour edits the query)
    track: []
    // open a tab of the side panel
    sideTab: [id: string]
}>()

const newAction = (): TourAction => ({ status: 'idle', message: '' })
const state = reactive({
    index: 0,
    example: '',
    actions: { property: newAction(), link: newAction() },
})
const index = computed(() => state.index)
const step = computed(() => STEPS[state.index])
const has_query = computed(() => (props.store?.nodes.length ?? 0) > 0)
const can_continue = computed(() => step.value.id != 'pick' || has_query.value)
const agent_online = computed(() => props.agent.state.status == 'open')

/** Shows the outcome of a tour edit. */
const ActionStatus = defineComponent({
    props: { action: { type: Object as PropType<TourAction>, required: true }, running: { type: String, required: true } },
    setup(p) {
        return () => {
            const icon = { idle: '', running: 'mdi-loading mdi-spin', done: 'mdi-check-circle-outline', failed: 'mdi-alert-circle-outline' }[p.action.status]
            const text = p.action.status == 'running' ? p.running : p.action.message
            return text ? h('p', { class: ['tour_action', `tour_action_${p.action.status}`] }, [h(OnsetIcon, { icon }), ' ', text]) : null
        }
    },
})

// --- steps

watch(() => introTour.run, () => {
    Object.assign(state, { index: 0, example: '', actions: { property: newAction(), link: newAction() } })
})

const go = (i: number) => {
    if (i < 0 || i >= STEPS.length || (i > state.index && !can_continue.value)) {
        return
    }
    state.index = i
    enterStep(STEPS[i].id)
}
const enterStep = (id: StepId) => {
    focusNode()
    if (id == 'agent') {
        emit('sideTab', 'chat')
    }
}

// --- the node the editing steps point at: its handles stay visible, the step's handle is highlighted

const focusedNode = () => props.store?.nodes.find((n) => n.internal_id == introTour.focus?.node) ?? null
// links with a chosen relation (a node dropped from a handle is linked before its relation is picked)
const relationCount = () => props.store?.links.filter((l) => l.initialized).length ?? 0
const focus_label = computed(() => focusedNode()?.label ?? 'a node')
// what the focused node looked like when the step started, to notice the user's own edit
const baseline = { props: 0, links: 0 }
const focusNode = () => {
    const handle = step.value.handle
    const store = props.store
    if (handle === undefined || !store?.nodes.length) {
        introTour.focus = null
        return
    }
    // the property step: a node without properties yet; otherwise the first node
    const node = (step.value.id == 'property' ? candidateNodes(store)[0] : null) ?? store.nodes[0]
    introTour.focus = { node: node.internal_id, handle }
    baseline.props = node.subqueries?.length ?? 0
    baseline.links = relationCount()
}
const step_action = computed(() => {
    const id = step.value.id
    return id == 'property' || id == 'link' ? state.actions[id] : null
})
const doStepAction = () => {
    if (step.value.id == 'property') {
        runAction(state.actions.property, addProperty)
    } else if (step.value.id == 'link') {
        runAction(state.actions.link, addLinkedNode)
    }
}
// the user made the step's edit by hand
watch(() => [focusedNode()?.subqueries?.length ?? 0, relationCount()], ([n_props, n_links]) => {
    const node = focusedNode()
    if (!introTour.open || !node) {
        return
    }
    if (step.value.id == 'property' && state.actions.property.status == 'idle' && n_props > baseline.props) {
        Object.assign(state.actions.property, { status: 'done', message: `Done: ${node.label} has a new property.` })
    } else if (step.value.id == 'link' && state.actions.link.status == 'idle' && n_links > baseline.links) {
        Object.assign(state.actions.link, { status: 'done', message: 'Done: the query has a new node and edge.' })
    }
})
// the example arrives after the step changed (or the focused node was removed): focus again
watch(() => props.store?.nodes.length ?? 0, () => {
    if (introTour.open && step.value.handle !== undefined && !focusedNode()) {
        focusNode()
    }
})

const pickExample = (example: MixedResponse, message: string) => {
    state.example = message
    // a new example: the edits of the tour start over
    state.actions = { property: newAction(), link: newAction() }
    emit('example', example)
    go(1)
}

// --- the tour's edits: what the property and link selectors of the editor do on a click

const runAction = async (action: TourAction, run: () => Promise<string>) => {
    if (!props.store?.nodes.length) {
        Object.assign(action, { status: 'failed', message: 'The editor is empty: pick an example first.' })
        return
    }
    action.status = 'running'
    emit('track')
    // the change tracking starts from the query before the edit
    await nextTick()
    try {
        Object.assign(action, { status: 'done', message: await run() })
    } catch (e) {
        console.error('Introduction tour edit failed', e)
        Object.assign(action, { status: 'failed', message: `That did not work (${e}). Try it by hand.` })
    }
}

// outgoing links (properties or relations) of the node that have instances: an edit without any
// would leave the example query without results
const searchLinks = async (node: SubjectNode, relation_type: RELATION_TYPE) => {
    const response = await api.classes.searchClassesClassesSearchPost({
        q: '', from_id: node.subject_id, to_id: null, type: RETURN_TYPE.Link,
        limit: 50, skip: 0, relation_type,
    })
    return response.data.results.map((result) => new MixedResponse<SubjectNode>(result))
        .filter((option) => option.link && (option.link.instance_count ?? 0) > 0)
}
// the first few nodes: the one the step points at, then those without properties yet
const candidateNodes = (store: NodeLinkRepository) => [...store.nodes]
    .sort((a, b) => (a.subqueries?.length ?? 0) - (b.subqueries?.length ?? 0))
    .sort((a, b) => Number(b.internal_id == introTour.focus?.node) - Number(a.internal_id == introTour.focus?.node))
    .slice(0, 3)

const addProperty = async (): Promise<string> => {
    const store = props.store!
    for (const node of candidateNodes(store)) {
        const shown = new Set((node.subqueries ?? []).map((sq) => (sq as QueryProp).property_id))
        const option = (await searchLinks(node, RELATION_TYPE.Property))
            .find((o) => QueryProp.validProp(o.link.to_proptype) && !shown.has(o.link.property_id))
        if (option) {
            option.link.from_internal_id = node.internal_id
            node.subqueries = [...(node.subqueries ?? []), QueryProp.constructProp(option.link)]
            return `Added the property “${option.link.label}” to ${node.label}.`
        }
    }
    // no typed property: the label, like the Label button of the property selector
    const node = focusedNode() ?? store.nodes[0]
    const link = new Link()
    Object.assign(link, {
        from_id: node.subject_id, from_internal_id: node.internal_id, from_subject: node,
        property_id: 'rdfs:label', to_proptype: 'xsd:string', label: node.label,
    })
    node.subqueries = [...(node.subqueries ?? []), QueryProp.constructProp(link)]
    return `Added the label of ${node.label} as a property.`
}

const addLinkedNode = async (): Promise<string> => {
    const store = props.store!
    const present = new Set(store.nodes.map((n) => n.subject_id))
    for (const node of candidateNodes(store)) {
        const options = await searchLinks(node, RELATION_TYPE.Instance)
        // a class that is not in the query yet, if there is one
        const option = options.find((o) => !present.has(o.link.to_id)) ?? options[0]
        if (!option) {
            continue
        }
        const selected = option.store.to(option.link)
        const target = new SubjectNode({ subject_id: selected?.subject_id ?? option.link.to_id, label: selected?.label ?? option.link.to_id })
        fitNode(target)
        const link = Link.betweenNodes(node, target).links[0]
        Object.assign(link, {
            to_id: option.link.to_id, label: option.link.label, link_type: option.link.link_type,
            property_id: option.link.property_id, instance_count: option.link.instance_count, initialized: true,
        })
        placeNodes(store.nodes, [target], [{ from: node.internal_id, to: target.internal_id }])
        store.nodes.push(target)
        store.links.push(link)
        return `Linked ${node.label} to a new ${target.label} node via “${link.label}”.`
    }
    throw new Error('no relations with instances found for the nodes of this query')
}

// --- agent

const agent_prompts = computed(() => {
    const label = props.store?.nodes[0]?.label ?? 'result'
    return [
        `Add another class that is related to ${label}.`,
        'Show the label of every node as a property.',
    ]
})
const askAgent = (prompt: string) => {
    emit('sideTab', 'chat')
    props.agent.send(prompt)
}

// --- placement next to the highlighted element

const card = ref<HTMLElement | null>(null)
const frame = reactive({
    left: 0, top: 0,
    highlight: null as { left: number, top: number, width: number, height: number } | null,
    // centre of the highlighted handle
    handle: null as { x: number, y: number } | null,
})
const GAP = 12
const MARGIN = 16
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(v, hi))
const place = () => {
    const el = card.value
    if (!introTour.open || !el) {
        return
    }
    const vw = window.innerWidth
    const vh = window.innerHeight
    const w = el.offsetWidth
    const h = el.offsetHeight
    const target = step.value.target ? document.querySelector<HTMLElement>(`[data-tour="${step.value.target}"]`) : null
    const r = target?.getBoundingClientRect()
    let left = (vw - w) / 2
    let top = (vh - h) / 3
    const focus = introTour.focus
    const handle_el = focus?.handle
        ? document.querySelector<SVGElement>(`[data-tour-node="${focus.node}"] [data-tour-handle="${focus.handle}"]`)
        : null
    const hr = handle_el?.getBoundingClientRect()
    frame.handle = hr && hr.width > 0 ? { x: hr.left + hr.width / 2, y: hr.top + hr.height / 2 } : null
    if (r && r.width > 0 && r.height > 0) {
        frame.highlight = { left: r.left, top: r.top, width: r.width, height: r.height }
        if (step.value.placement == 'left' && r.left - GAP - w >= MARGIN) {
            left = r.left - GAP - w
            top = r.top + GAP
        } else if (frame.handle && frame.handle.x > r.left + r.width / 2) {
            // the handle (and the selector it opens) is on the right: keep the card out of its way
            left = r.left + GAP
            top = r.bottom - h - GAP
        } else {
            left = r.right - w - GAP
            top = r.bottom - h - GAP
        }
    } else {
        frame.highlight = null
    }
    frame.left = clamp(left, MARGIN, vw - w - MARGIN)
    frame.top = clamp(top, MARGIN, vh - h - MARGIN)
}
// layout changes (side panel, results, wrapping toolbars) move the targets: follow them
let timer: ReturnType<typeof setInterval> | null = null
const stopFollowing = () => {
    if (timer) {
        clearInterval(timer)
        timer = null
    }
    window.removeEventListener('resize', place)
}
watch(() => introTour.open, async (open) => {
    stopFollowing()
    if (open) {
        window.addEventListener('resize', place)
        timer = setInterval(place, 300)
        await nextTick()
        place()
        card.value?.focus({ preventScroll: true })
    }
}, { immediate: true })
watch(() => [state.index, state.actions.property.status, state.actions.link.status], () => nextTick(place))
onBeforeUnmount(stopFollowing)
</script>
<style scoped>
.tour_highlight {
    position: fixed;
    z-index: 1000;
    pointer-events: none;
    outline: 2px solid var(--c-accent);
    outline-offset: 2px;
    box-shadow: 0 0 0 4px var(--c-accent-soft);
    transition: all 0.2s ease;
}

.tour_handle {
    position: fixed;
    z-index: 1000;
    width: 28px;
    height: 28px;
    margin: -14px 0 0 -14px;
    pointer-events: none;
    border: 3px solid var(--c-accent);
    border-radius: 50%;
    animation: tour_pulse 1.2s ease-out infinite;
}

@keyframes tour_pulse {
    0% {
        transform: scale(0.7);
        opacity: 1;
    }

    100% {
        transform: scale(1.6);
        opacity: 0;
    }
}

@media (prefers-reduced-motion: reduce) {
    .tour_handle {
        animation: none;
    }
}

.tour_card {
    position: fixed;
    z-index: 1001;
    width: min(22rem, calc(100vw - 32px));
    max-height: calc(100vh - 32px);
    display: flex;
    flex-direction: column;
    font-size: var(--fs-sm);
    background: var(--c-surface);
    border: 1px solid var(--c-accent);
    border-radius: var(--radius);
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.2);
    transition: left 0.2s ease, top 0.2s ease;
}

.tour_card:focus {
    outline: none;
}

.tour_header,
.tour_footer {
    display: flex;
    align-items: center;
    gap: var(--space-1);
    padding: var(--space-1) var(--space-1) var(--space-1) var(--space-2);
}

.tour_header {
    border-bottom: 1px solid var(--c-border);
}

.tour_footer {
    border-top: 1px solid var(--c-border);
}

.tour_count {
    font-size: var(--fs-xs);
    opacity: 0.7;
}

.tour_body {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    padding: var(--space-2);
    line-height: 1.4;
}

.tour_body p,
.tour_body ul {
    margin: 0 0 var(--space-2);
}

.tour_body ul {
    padding-left: 1.2rem;
}

.tour_note {
    font-size: var(--fs-xs);
    opacity: 0.8;
}

.tour_examples {
    margin-bottom: var(--space-2);
}

.tour_action {
    padding: var(--space-1) var(--space-2);
    background: var(--c-accent-soft);
}

.tour_action_failed {
    color: #b3261e;
    background: #fbeaea;
}

.tour_prompts {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: var(--space-1);
}

/* prompts are sentences: let them wrap inside the button */
.tour_prompt {
    height: auto;
    min-height: var(--control-h-sm);
    padding: var(--space-1);
    justify-content: flex-start;
    text-align: left;
    white-space: normal;
    line-height: 1.3;
}

.tour_dots {
    display: flex;
    gap: 3px;
}

.tour_dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--c-border);
}

.tour_dot_current {
    background: var(--c-accent);
}
</style>
