import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'
import type { Quota } from '../api/types'

interface AuthState {
  token: string | null
  userId: string | null
  quota: Quota | null
  setSession: (token: string, userId: string, quota: Quota) => void
  setQuota: (quota: Quota) => void
  logout: () => void
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      userId: null,
      quota: null,
      setSession: (token, userId, quota) => set({ token, userId, quota }),
      setQuota: (quota) => set({ quota }),
      logout: () => set({ token: null, userId: null, quota: null }),
    }),
    {
      name: 'smart-travel-auth',
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({ token: state.token, userId: state.userId, quota: state.quota }),
    },
  ),
)
