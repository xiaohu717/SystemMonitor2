import { lazy, Suspense, type ReactNode } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { PageLoading } from './components/LoadingState'

const Dashboard = lazy(() => import('./pages/Dashboard').then((module) => ({ default: module.Dashboard })))
const Servers = lazy(() => import('./pages/Servers').then((module) => ({ default: module.Servers })))
const Systems = lazy(() => import('./pages/Systems').then((module) => ({ default: module.Systems })))
const Rules = lazy(() => import('./pages/Rules').then((module) => ({ default: module.Rules })))
const Changes = lazy(() => import('./pages/Changes').then((module) => ({ default: module.Changes })))
const Approvals = lazy(() => import('./pages/Approvals').then((module) => ({ default: module.Approvals })))
const Alerts = lazy(() => import('./pages/Alerts').then((module) => ({ default: module.Alerts })))
const Notifications = lazy(() => import('./pages/Notifications').then((module) => ({ default: module.Notifications })))
const Logs = lazy(() => import('./pages/Logs').then((module) => ({ default: module.Logs })))

function page(element: ReactNode) {
  return <Suspense fallback={<PageLoading label="正在加载页面…" />}>{element}</Suspense>
}

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={page(<Dashboard />)} />
        <Route path="systems" element={page(<Systems />)} />
        <Route path="servers" element={page(<Servers />)} />
        <Route path="rules" element={page(<Rules />)} />
        <Route path="changes" element={page(<Changes />)} />
        <Route path="approvals" element={page(<Approvals />)} />
        <Route path="alerts" element={page(<Alerts />)} />
        <Route path="notifications" element={page(<Notifications />)} />
        <Route path="logs" element={page(<Logs />)} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}