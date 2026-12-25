import type {
  UserRegisterRequest,
  UserResponse,
} from '../types/auth'
import api from './api'

export async function register(
  payload: UserRegisterRequest,
): Promise<UserResponse> {
  const { data } = await api.post<UserResponse>('/api/auth/register', payload)
  return data
}

export { signIn as login } from './api'

export async function getCurrentUser(): Promise<UserResponse> {
  const { data } = await api.get<UserResponse>('/api/auth/me')
  return data
}
