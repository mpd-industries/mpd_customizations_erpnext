import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import { FrappeUI, setConfig, frappeRequest } from 'frappe-ui'

import App from './App.vue'
import './index.css'

setConfig('resourceFetcher', frappeRequest)

const router = createRouter({
  history: createWebHistory('/boards'),
  routes: [
    { path: '/', name: 'projects', component: () => import('./views/Projects.vue') },
    { path: '/p/:project', name: 'board', component: () => import('./views/Board.vue') },
    { path: '/person/:user', name: 'person', component: () => import('./views/Person.vue') },
  ],
})

createApp(App).use(router).use(FrappeUI).mount('#app')
