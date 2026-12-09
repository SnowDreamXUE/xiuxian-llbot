import { createRouter, createWebHistory } from 'vue-router'
import { useSession } from './stores/session'
import AppShell from './layouts/AppShell.vue'
import LoginView from './views/LoginView.vue'
import DashboardView from './views/DashboardView.vue'
import ConfigDomainView from './views/ConfigDomainView.vue'
import ListEditorView from './views/ListEditorView.vue'
import CaptchaView from './views/CaptchaView.vue'
import HerbView from './views/HerbView.vue'
import UsersView from './views/UsersView.vue'
import AuditView from './views/AuditView.vue'
import ProfileView from './views/ProfileView.vue'

const adminMeta = { requiresAuth: true, requiresAdmin: true }

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/login', component: LoginView, meta: { guestOnly: true } },
    {
      path: '/', component: AppShell, meta: { requiresAuth: true },
      children: [
        { path: '', component: DashboardView },
        { path: 'daily/tasks', component: ConfigDomainView, props: { domain: 'tasks' }, meta: adminMeta },
        { path: 'daily/cooldown', component: ConfigDomainView, props: { domain: 'cooldown' }, meta: adminMeta },
        { path: 'daily/realm', component: ConfigDomainView, props: { domain: 'realm' }, meta: adminMeta },
        { path: 'extend/market', component: ConfigDomainView, props: { domain: 'market' }, meta: adminMeta },
        { path: 'extend/gift', component: ListEditorView, props: { kind: 'gift' }, meta: adminMeta },
        { path: 'extend/herb', component: HerbView, meta: adminMeta },
        { path: 'captcha', component: CaptchaView, meta: adminMeta },
        { path: 'custom-commands', component: ListEditorView, props: { kind: 'custom' }, meta: adminMeta },
        { path: 'dual', component: ListEditorView, props: { kind: 'dual' }, meta: adminMeta },
        { path: 'users', component: UsersView, meta: adminMeta },
        { path: 'audit', component: AuditView, meta: adminMeta },
        { path: 'system/connection', component: ConfigDomainView, props: { domain: 'connection' }, meta: adminMeta },
        { path: 'system/advanced', component: ConfigDomainView, props: { domain: 'advanced' }, meta: adminMeta },
        { path: 'profile', component: ProfileView },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0, behavior: 'smooth' }),
})

router.beforeEach(async to => {
  const session = useSession()
  if (!session.loaded) {
    try {
      await session.load()
    } catch {
      session.clear()
    }
  }
  if (to.meta.guestOnly) return session.user ? '/' : true
  if (to.meta.requiresAuth && !session.user) return '/login'
  if (session.user?.must_change_password && to.path !== '/profile') return '/profile'
  if (to.meta.requiresAdmin && session.user?.role !== 'admin') return '/'
  return true
})
