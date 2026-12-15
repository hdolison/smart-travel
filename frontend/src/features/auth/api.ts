import { requestJson } from '../../shared/api/http'
import type { LoginResponse, MeResponse } from '../../shared/api/types'

export function login(userId: string, secret: string) {
  return requestJson<LoginResponse>('/api/v1/auth/login', {
    method: 'POST',
    body: JSON.stringify({ userId, secret }),
  })
}

export function me() {
  return requestJson<MeResponse>('/api/v1/auth/me')
}

export function completeOnboarding() {
  return requestJson<void>('/api/v1/auth/onboarding', { method: 'POST' })
}
