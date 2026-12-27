import { createRouter, createWebHistory } from 'vue-router'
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

const adminMeta = { requiresAuth: true, requiresAdmin: true }

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/login', component: LoginView, meta: { guestOnly: true } },
    {
      path: '/settings/lists',
      redirect: to => {
        const destinations: Record<string, string> = {
          '#gift-whitelist': '/extend/gift',
          '#custom-commands': '/custom-commands',
          '#captcha-settings': '/captcha',
          '#captcha-providers': '/captcha',
        }
        return { path: destinations[to.hash] ?? '/dual', hash: to.hash }
      },
    },
    { path: '/settings/connection', redirect: '/system/connection' },
    { path: '/settings/tasks', redirect: '/daily/tasks' },
    { path: '/operations', redirect: '/' },
    { path: '/password', redirect: '/profile' },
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
  scrollBehavior: to => to.hash ? { el: to.hash, top: 80 } : { top: 0 },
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
  if (to.meta.requiresAuth && !session.user) {
    return { path: '/login', query: { next: to.fullPath } }
  }
  if (session.user?.must_change_password && to.path !== '/profile') return '/profile'
  if (to.meta.requiresAdmin && session.user?.role !== 'admin') return '/'
  return true
})
