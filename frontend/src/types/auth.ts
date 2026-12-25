export interface UserRegisterRequest {
  email: string
  full_name: string
  password: string
}

export interface UserLoginRequest {
  email: string
  password: string
}

export interface UserResponse {
  id: number
  email: string
  full_name: string
  is_active: boolean
  created_at: string
}

export interface TokenResponse {
  session_id: string
  access_token: string
  token_type: 'bearer'
  expires_in: number
  user: UserResponse
}
