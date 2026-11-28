import { createRouter, createWebHistory } from 'vue-router'
import ConfigSelectView from '@/views/ConfigSelectView.vue'
import { listConfigs, setActiveConfig } from '@/utils/api'
import { OntoConfig } from '@/utils/sparql/ontoconfig'
const BASE_URL = import.meta.env.ONSET_SITE_BASE_URL || import.meta.env.BASE_URL || ""
const API_BASE_URL = import.meta.env.ONSET_API_BASE_URL || import.meta.env.API_BASE_URL || ""
console.log('SITE_BASE_URL:', BASE_URL, 'API_BASE_URL:', API_BASE_URL)
const routes = [
  {
    path: BASE_URL + '/',
    name: 'configs',
    component: ConfigSelectView
  },
  // the ontology builder is not bound to a configuration: before /:configId
  {
    path: BASE_URL + '/onto-builder',
    name: 'onto-builder',
    component: () => import('@/views/OntoBuilderSelectView.vue')
  },
  {
    path: BASE_URL + '/onto-builder/:builderId',
    name: 'onto-builder-session',
    component: () => import('@/views/OntoBuilder.vue')
  },
  // Every page below operates on the configuration given by the first path segment
  {
    path: BASE_URL + '/:configId',
    redirect: to => ({ name: 'explore', params: to.params })
  },
  {
    path: BASE_URL + '/:configId/explore',
    name: 'explore',
    component: () => import('@/views/OntologyExplorative.vue')
  },
  {
    path: BASE_URL + '/:configId/circles',
    name: 'circles',
    component: () => import('@/views/3D-Circles.vue')
  },
  {
    path: BASE_URL + '/:configId/graph',
    name: 'graph',
    component: () => import('@/views/OntologyGraph.vue')
  },
  {
    path: BASE_URL + '/:configId/linked-circles',
    name: 'linked-circles',
    component: () => import('@/views/LinkedOntology.vue')
  },
  {
    path: BASE_URL + '/:pathMatch(.*)*',
    redirect: '/'
  }
]
console.log('Router routes:', routes)
const router = createRouter({
  history: createWebHistory(),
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
