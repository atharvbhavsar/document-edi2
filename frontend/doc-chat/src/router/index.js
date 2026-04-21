/**
 * router/index.js
 *
 * Router configuration
 */

import { createRouter, createWebHistory } from 'vue-router'

// Pages
import Landing from '../pages/Landing.vue'
import Login from '../pages/Login.vue'
import AuthCallback from '../pages/AuthCallback.vue'
import Chat from '../pages/index.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'landing',
      component: Landing
    },
    {
      path: '/login',
      name: 'login',
      component: Login
    },
    {
      path: '/auth/callback',
      name: 'auth-callback',
      component: AuthCallback
    },
    {
      path: '/chat',
      name: 'chat',
      component: Chat
    }
  ]
})

export default router