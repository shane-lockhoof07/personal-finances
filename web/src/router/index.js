import { createRouter, createWebHistory } from 'vue-router'
import { ensureChecked, isLoggedIn } from '@/composables/useAuth'

// Each page is its own chunk, so a visit loads one page's code and not all of it.
const routes =[
    {
        path: "/login",
        name: "login",
        component: () => import('@/pages/Login.vue'),
        meta: { public: true }
    },
    {
        path: "/",
        name: "spendingInfoView",
        component: () => import('@/pages/SpendingInfoView.vue')
    },
    {
        path: "/catTransactions",
        name: "catTransactions",
        component: () => import('@/pages/CatTransactions.vue')
    },
    {
        path: "/bigMoneyTransfers",
        name: "bigMoneyTransfers",
        component: () => import('@/pages/BigMoneyTransfers.vue')
    },
    {
        path: "/netWorth",
        name: "netWorth",
        component: () => import('@/pages/NetWorth.vue')
    },
    {
        path: "/budget",
        name: "budget",
        component: () => import('@/pages/Budget.vue')
    },
    {
        path: "/reports",
        name: "reports",
        component: () => import('@/pages/Reports.vue')
    },
    {
        path: "/settings",
        name: "settings",
        component: () => import('@/pages/Settings.vue')
    },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
})

// Auth guard: redirect to /login for protected routes when not logged in,
// and away from /login when already authenticated.
router.beforeEach(async (to) => {
  await ensureChecked()
  if (!to.meta.public && !isLoggedIn.value) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.name === 'login' && isLoggedIn.value) {
    return { path: '/' }
  }
  return true
})

// Workaround for https://github.com/vitejs/vite/issues/11804
router.onError((err, to) => {
  if (err?.message?.includes?.('Failed to fetch dynamically imported module')) {
    if (!localStorage.getItem('vuetify:dynamic-reload')) {
      console.log('Reloading page to fix dynamic import error')
      localStorage.setItem('vuetify:dynamic-reload', 'true')
      // to.fullPath is router-relative; prepend the base so the reload does
      // not drop out of the app when it is served under a path prefix.
      location.assign(
        `${import.meta.env.BASE_URL}${to.fullPath}`.replace(/\/{2,}/g, "/")
      )
    } else {
      console.error('Dynamic import error, reloading page did not fix it', err)
    }
  } else {
    console.error(err)
  }
})

router.isReady().then(() => {
  localStorage.removeItem('vuetify:dynamic-reload')
})

export default router
