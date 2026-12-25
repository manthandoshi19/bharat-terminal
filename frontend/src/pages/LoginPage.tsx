import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { AuthShell } from '../components/AuthShell'
import { ErrorBanner } from '../components/ErrorBanner'
import { PasswordField } from '../components/PasswordField'
import { useAuth } from '../hooks/useAuth'
import { normalizeApiError } from '../utils/errors'

interface LoginLocationState {
  from?: { pathname?: string }
  registeredEmail?: string
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export default function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const state = (location.state ?? {}) as LoginLocationState

  const [email, setEmail] = useState<string>(state.registeredEmail ?? '')
  const [password, setPassword] = useState<string>('')
  const [emailError, setEmailError] = useState<string | undefined>(undefined)
  const [passwordError, setPasswordError] = useState<string | undefined>(
    undefined,
  )
  const [apiError, setApiError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState<boolean>(false)

  const validate = (): boolean => {
    const trimmedEmail = email.trim()
    let valid = true

    if (!trimmedEmail) {
      setEmailError('Email address is required.')
      valid = false
    } else if (trimmedEmail.length > 255 || !EMAIL_PATTERN.test(trimmedEmail)) {
      setEmailError('Enter a valid email address.')
      valid = false
    } else {
      setEmailError(undefined)
    }

    if (!password) {
      setPasswordError('Password is required.')
      valid = false
    } else if (password.length > 128) {
      setPasswordError('Password must be 128 characters or fewer.')
      valid = false
    } else {
      setPasswordError(undefined)
    }

    return valid
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setApiError(null)
    if (!validate()) {
      return
    }

    setSubmitting(true)
    try {
      await login({
        email: email.trim().toLowerCase(),
        password,
      })
      const destination =
        state.from?.pathname && state.from.pathname !== '/login'
          ? state.from.pathname
          : '/dashboard'
      navigate(destination, { replace: true })
    } catch (error) {
      setApiError(normalizeApiError(error).message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthShell
      title="Sign in to Bharat Terminal"
      subtitle="Authenticate with your workspace credentials to access market analytics."
      footer={
        <div className="flex items-center justify-between gap-2">
          <span>Need an account?</span>
          <Link
            to="/register"
            className="font-mono text-[11px] text-accent transition-colors hover:text-primary"
          >
            Create account &rarr;
          </Link>
        </div>
      }
    >
      {state.registeredEmail && !apiError && (
        <div
          role="status"
          className="border border-gain/40 bg-gain/10 px-3.5 py-2.5 text-xs text-primary"
        >
          <p className="font-mono text-[11px] font-semibold uppercase tracking-wider text-gain">
            Account Created
          </p>
          <p className="mt-0.5 text-secondary">
            Registration succeeded. Sign in with your password to continue.
          </p>
        </div>
      )}

      {apiError && (
        <ErrorBanner
          title="Sign-In Failed"
          message={apiError}
          onDismiss={() => setApiError(null)}
        />
      )}

      <form onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4">
        <div className="space-y-1.5">
          <label
            htmlFor="login-email"
            className="block font-mono text-[11px] font-medium uppercase tracking-wider text-secondary"
          >
            Email
          </label>
          <input
            id="login-email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            autoComplete="email"
            placeholder="analyst@institution.in"
            disabled={submitting}
            aria-invalid={emailError ? true : undefined}
            className="w-full border border-hairline bg-canvas px-3 py-2 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
          />
          {emailError && <p className="text-[11px] text-loss">{emailError}</p>}
        </div>

        <PasswordField
          id="login-password"
          label="Password"
          value={password}
          onChange={setPassword}
          autoComplete="current-password"
          placeholder="Enter your password"
          disabled={submitting}
          error={passwordError}
        />

        <button
          type="submit"
          disabled={submitting}
          className="w-full border border-accent/60 bg-elevated px-4 py-2 font-mono text-xs font-medium uppercase tracking-wider text-primary transition-colors hover:border-accent hover:bg-accent/15 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting ? 'Signing in...' : 'Sign In'}
        </button>
      </form>
    </AuthShell>
  )
}
