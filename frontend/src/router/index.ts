import { createRouter, createWebHistory } from 'vue-router'
import ConfigSelectView from '@/views/ConfigSelectView.vue'
import { listConfigs, setActiveConfig } from '@/utils/api'
import { OntoConfig } from '@/utils/sparql/ontoconfig'
// Site base: a path (`/query-editor`) or a full URL (`https://host/query-editor`); only its path is used.
// A placeholder that env.sh did not substitute (no OS_SITE_BASE_URL set) means the site root.
const SITE_BASE_URL = import.meta.env.ONSET_SITE_BASE_URL ?? ""
const BASE_PATH = SITE_BASE_URL.startsWith("OS_") ? "" : new URL(SITE_BASE_URL || "/", window.location.origin).pathname.replace(/\/+$/, "")
console.log('SITE_BASE_URL:', SITE_BASE_URL, '-> base path:', BASE_PATH)
const routes = [
  {
    path: '/',
    name: 'configs',
    component: ConfigSelectView
  },
  // the ontology builder is not bound to a configuration: before /:configId
  {
    path: '/onto-builder',
    name: 'onto-builder',
    component: () => import('@/views/OntoBuilderSelectView.vue')
  },
  {
    path: '/onto-builder/:builderId',
    name: 'onto-builder-session',
    component: () => import('@/views/OntoBuilder.vue')
  },
  // Every page below operates on the configuration given by the first path segment
  {
    path: '/:configId',
    redirect: to => ({ name: 'explore', params: to.params })
  },
  {
    path: '/:configId/explore',
    name: 'explore',
    component: () => import('@/views/OntologyExplorative.vue')
  },
  // hidden (not linked): editor/results/history of a query given by a script, for paper figures
  // (exploration/figures/export_figures.py); bare: without the app header and page padding
  {
    path: '/:configId/figure',
    name: 'figure',
    component: () => import('@/views/FigureView.vue'),
    meta: { bare: true }
  },
  {
    path: '/:configId/circles',
    name: 'circles',
    component: () => import('@/views/3D-Circles.vue')
  },
  {
    path: '/:configId/graph',
    name: 'graph',
    component: () => import('@/views/OntologyGraph.vue')
  },
  {
    path: '/:configId/linked-circles',
    name: 'linked-circles',
    component: () => import('@/views/LinkedOntology.vue')
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/'
  }
]
console.log('Router routes:', routes)
const router = createRouter({
  history: createWebHistory(BASE_PATH),
  routes: routes as any
})

// Activate the configuration addressed by the route before any page (and thus any API call) runs
router.beforeEach(async (to) => {
  const configId = to.params.configId as string | undefined
  if (!configId) {
    setActiveConfig(null)
    return true
  }
  try {
    const configs = await listConfigs()
    if (!configs.some(c => c.id === configId)) {
      return { name: 'configs', query: { unknown: configId } }
    }
    setActiveConfig(configId)
    await OntoConfig.ensureConfig()
    return true
  } catch (e) {
    console.error(`Failed to load configuration '${configId}'`, e)
    setActiveConfig(null)
    return { name: 'configs', query: { failed: configId } }
  }
})

export default router
