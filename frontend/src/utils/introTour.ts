// Visibility of the explore view's introduction tour (components/explore/IntroTour.vue).
// The explore view opens it on the first visit (remembered in the browser), the "?" button
// of the app header opens it again.
import { reactive } from 'vue'

const SEEN_KEY = 'onset:intro-tour-seen'

/** A handle of an editor node (components/explore/elements/Node.vue, data-tour-handle). */
export type TourHandle = 'from' | 'to' | 'prop' | 'type'

export const introTour = reactive({
    open: false,
    // bumped on every opening, so the tour starts from its first step
    run: 0,
    // the editor node whose handles the tour keeps visible, and the handle it points at
    focus: null as { node: string, handle: TourHandle | null } | null,
})

/** Whether the tour was shown in this browser before (true if the storage is unavailable). */
export function introTourSeen(): boolean {
    try {
        return localStorage.getItem(SEEN_KEY) != null
    } catch {
        return true
    }
}

export function openIntroTour() {
    introTour.run++
    introTour.open = true
    try {
        localStorage.setItem(SEEN_KEY, new Date().toISOString())
    } catch {
        // shown again next time
    }
}

export function closeIntroTour() {
    introTour.open = false
    introTour.focus = null
}
