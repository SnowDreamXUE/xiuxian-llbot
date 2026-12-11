import { createRouter, createWebHistory } from 'vue-router'
import { useAccounts } from './stores/accounts'
import { useSession } from './stores/session'
import AppShell from './layouts/AppShell.vue'

const LoginView = () => import('./views/LoginView.vue')
const DashboardView = () => import('./views/DashboardView.vue')
const ConfigDomainView = () => import('./views/ConfigDomainView.vue')
const ListEditorView = () => import('./views/ListEditorView.vue')
const CaptchaView = () => import('./views/CaptchaView.vue')
const HerbView = () => import('./views/HerbView.vue')
const UsersView = () => import('./views/UsersView.vue')
const AuditView = () => import('./views/AuditView.vue')
const ProfileView = () => import('./views/ProfileView.vue')
const LogsView = () => import('./views/LogsView.vue')
const SystemSettingsView = () => import('./views/SystemSettingsView.vue')

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/login', component: LoginView, meta: { guestOnly: true } },
    {
      path: '/', component: AppShell, meta: { requiresAuth: true },
      children: [
        { path: '', component: { render: () => null } },
        { path: 'accounts', redirect: '/' },
        { path: 'account-unavailable', component: () => import('./views/AccountUnavailableView.vue') },
        { path: 'accounts/:accountId', component: DashboardView, meta: { accountPage: true } },
        { path: 'accounts/:accountId/config/:domain(tasks|cooldown|realm|market|connection|advanced)', component: ConfigDomainView, props: true, meta: { accountPage: true } },
        { path: 'accounts/:accountId/lists/:kind(gift|dual|custom)', component: ListEditorView, props: true, meta: { accountPage: true } },
        { path: 'accounts/:accountId/captcha', component: CaptchaView, props: true, meta: { accountPage: true } },
        { path: 'accounts/:accountId/herb', component: HerbView, meta: { accountPage: true } },
        { path: 'accounts/:accountId/logs', component: LogsView, props: true, meta: { accountPage: true } },
        { path: 'admin/users', component: UsersView, meta: { requiresAdmin: true } },
        { path: 'admin/audit', component: AuditView, meta: { requiresAdmin: true } },
        { path: 'admin/logs', component: LogsView, meta: { requiresAdmin: true } },
        { path: 'admin/system', component: SystemSettingsView, meta: { requiresAdmin: true } },
        { path: 'profile', component: ProfileView },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: to => to.hash ? { el: to.hash, top: 80 } : { top: 0 },
})

router.beforeEach(async to => {
  const session = useSession()
  const accounts = useAccounts()
  if (!session.loaded) {
    try {
      await session.load()
    } catch {
      session.clear()
    }
  }
  if (to.meta.guestOnly) return session.user ? '/' : true
  if (to.meta.requiresAuth && !session.user) {
    return { path: '/login', query: { next: to.fullPath } }
  }
  if (session.user?.must_change_password && to.path !== '/profile') return '/profile'
  if (to.meta.requiresAdmin && session.user?.role !== 'admin') return '/account-unavailable'

  if (session.user && (to.path === '/' || to.path === '/accounts')) {
    if (session.user.role === 'admin') return '/admin/users'
    const available = await loadAccounts(accounts).catch(() => null)
    if (available === null) return '/account-unavailable'
    if (available.length) return `/accounts/${available[0].id}`
    return '/account-unavailable'
  }

  if (to.meta.accountPage && session.user) {
    const available = await loadAccounts(accounts).catch(() => null)
    const accountId = Number(to.params.accountId)
    if (!available?.some(account => account.id === accountId)) return '/account-unavailable'
  }
  return true
})

async function loadAccounts(accounts: ReturnType<typeof useAccounts>) {
  return accounts.loaded ? accounts.items : accounts.load()
}
