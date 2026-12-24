import type {
  TokenResponse,
  UserLoginRequest,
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

export async function login(payload: UserLoginRequest): Promise<TokenResponse> {
  const { data } = await api.post<TokenResponse>('/api/auth/login', payload)
  return data
}

export async function getCurrentUser(): Promise<UserResponse> {
  const { data } = await api.get<UserResponse>('/api/auth/me')
  return data
}
