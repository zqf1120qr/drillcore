import { createRouter, createWebHistory } from 'vue-router'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: () => import('../views/Overview.vue') },
    { path: '/catalog', name: 'catalog', component: () => import('../views/Catalog.vue') },
    { path: '/core', name: 'core', component: () => import('../views/Core.vue') },
    { path: '/admin', name: 'admin', component: () => import('../views/Admin.vue') },
    { path: '/endpoints', name: 'api', component: () => import('../views/Api.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior(to, from, saved) {
    if (saved) return saved
    if (to.name !== from.name) return { top: 0 }
  },
})
