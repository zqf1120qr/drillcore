import { createRouter, createWebHistory } from 'vue-router'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: () => import('../views/Overview.vue') },
    { path: '/query', name: 'query', component: () => import('../views/Query.vue') },
    { path: '/boreholes/:id(\\d+)', name: 'detail', component: () => import('../views/Detail.vue') },
    { path: '/analysis', name: 'analysis', component: () => import('../views/Analysis.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior(to, from, saved) {
    if (saved) return saved
    if (to.name !== from.name) return { top: 0 }
  },
})

