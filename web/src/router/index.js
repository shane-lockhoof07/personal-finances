import { createRouter, createWebHistory } from 'vue-router'
import SpendingInfoView from "@/pages/SpendingInfoView.vue"
import CatTransactions from '@/pages/CatTransactions.vue'
import BigMoneyTransfers from '@/pages/BigMoneyTransfers.vue'
import NetWorth from '@/pages/NetWorth.vue'
import Budget from '@/pages/Budget.vue'
import Reports from '@/pages/Reports.vue'
import Settings from '@/pages/Settings.vue'
import Login from '@/pages/Login.vue'
import { ensureChecked, isLoggedIn } from '@/composables/useAuth'

const routes =[
    {
        path: "/login",
        name: "login",
        component: Login,
        meta: { public: true }
    },
    {
        path: "/",
        name: "spendingInfoView",
        component: SpendingInfoView
    },
    {
        path: "/catTransactions",
        name: "catTransactions",
        component: CatTransactions
    },
    {
        path: "/bigMoneyTransfers",
        name: "bigMoneyTransfers",
        component: BigMoneyTransfers
    },
    {
        path: "/netWorth",
        name: "netWorth",
        component: NetWorth
    },
    {
        path: "/budget",
        name: "budget",
        component: Budget
    },
    {
        path: "/reports",
        name: "reports",
        component: Reports
    },
    {
        path: "/settings",
        name: "settings",
        component: Settings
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
