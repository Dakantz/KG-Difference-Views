import type { InjectionKey, Ref } from 'vue'

/**
 * Provided (true) by the hidden figure page (views/FigureView.vue): the result plots then fill their
 * panel with tight margins and without their download button, for the paper figures.
 */
export const FIGURE_MODE: InjectionKey<boolean> = Symbol('figure-mode')

/** Provided by the figure page: whether the result plots draw their legend (spec ``plot_legend``, default on). */
export const FIGURE_PLOT_LEGEND: InjectionKey<Readonly<Ref<boolean>>> = Symbol('figure-plot-legend')
