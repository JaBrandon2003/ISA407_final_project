import { http } from './client'

export interface AuthUser {
  id: string
  email: string
  name: string
}

export interface AuthResult {
  token: string
  user: AuthUser
}

export interface SendCodeResult {
  ok: boolean
  expires_in: number
  cooldown: number
}

export async function sendCode(email: string): Promise<SendCodeResult> {
  const { data } = await http.post<SendCodeResult>('/auth/send-code', { email })
  return data
}

export async function register(
  email: string,
  password: string,
  code: string,
): Promise<AuthResult> {
  const { data } = await http.post<AuthResult>('/auth/register', { email, password, code })
  return data
}

export async function login(email: string, password: string): Promise<AuthResult> {
  const { data } = await http.post<AuthResult>('/auth/login', { email, password })
  return data
}

export async function fetchMe(): Promise<AuthUser> {
  const { data } = await http.get<AuthUser>('/auth/me')
  return data
}
