import type { InjectionKey } from 'vue'

/**
 * Provided (true) by the hidden figure page (views/FigureView.vue): the result plots then fill their
 * panel with tight margins and without their download button, for the paper figures.
 */
export const FIGURE_MODE: InjectionKey<boolean> = Symbol('figure-mode')
