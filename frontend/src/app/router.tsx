import { createBrowserRouter, Navigate } from 'react-router-dom'
import { LoginPage } from '../features/auth/pages/LoginPage'
import { AuthorPage } from '../features/author/pages/AuthorPage'
import { ChatPage } from '../features/chat/pages/ChatPage'
import { useAuthStore } from '../shared/store/auth'
import type { ReactNode } from 'react'

function RequireAuth({ children }: { children: ReactNode }) {
  const token = useAuthStore((state) => state.token)
  if (!token) {
    return <Navigate to="/login" replace />
  }
  return children
}

function RootRedirect() {
  const token = useAuthStore((state) => state.token)
  return <Navigate to={token ? '/chat' : '/login'} replace />
}

export const router = createBrowserRouter([
  { path: '/', element: <RootRedirect /> },
  { path: '/login', element: <LoginPage /> },
  {
    path: '/chat',
    element: (
      <RequireAuth>
        <ChatPage />
      </RequireAuth>
    ),
  },
  { path: '/author', element: <AuthorPage /> },
  { path: '*', element: <Navigate to="/" replace /> },
])
