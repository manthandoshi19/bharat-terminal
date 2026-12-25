import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AuthShell } from '../components/AuthShell'
import { ErrorBanner } from '../components/ErrorBanner'
import { PasswordField } from '../components/PasswordField'
import { useAuth } from '../hooks/useAuth'
import { normalizeApiError } from '../utils/errors'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

interface FieldErrors {
  fullName?: string
  email?: string
  password?: string
  confirmPassword?: string
}

export default function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()

  const [fullName, setFullName] = useState<string>('')
  const [email, setEmail] = useState<string>('')
  const [password, setPassword] = useState<string>('')
  const [confirmPassword, setConfirmPassword] = useState<string>('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const [apiError, setApiError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState<boolean>(false)

  const validate = (): boolean => {
    const next: FieldErrors = {}
    const trimmedName = fullName.trim()
    const trimmedEmail = email.trim()

    if (!trimmedName) {
      next.fullName = 'Full name is required.'
    } else if (trimmedName.length > 100) {
      next.fullName = 'Full name must be 100 characters or fewer.'
    }

    if (!trimmedEmail) {
      next.email = 'Email address is required.'
    } else if (trimmedEmail.length > 255 || !EMAIL_PATTERN.test(trimmedEmail)) {
      next.email = 'Enter a valid email address.'
    }

    if (!password) {
      next.password = 'Password is required.'
    } else if (password.length < 8) {
      next.password = 'Password must be at least 8 characters.'
    } else if (password.length > 128) {
      next.password = 'Password must be 128 characters or fewer.'
    }

    if (!confirmPassword) {
      next.confirmPassword = 'Confirm your password.'
    } else if (confirmPassword !== password) {
      next.confirmPassword = 'Passwords do not match.'
    }

    setErrors(next)
    return Object.keys(next).length === 0
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setApiError(null)
    if (!validate()) {
      return
    }

    setSubmitting(true)
    try {
      const created = await register({
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
        password,
      })
      navigate('/login', {
        replace: true,
        state: { registeredEmail: created.email },
      })
    } catch (error) {
      const normalized = normalizeApiError(error)
      setApiError(normalized.message)
      if (normalized.fieldErrors) {
        setErrors((prev) => ({
          ...prev,
          fullName: normalized.fieldErrors?.full_name ?? prev.fullName,
          email: normalized.fieldErrors?.email ?? prev.email,
          password: normalized.fieldErrors?.password ?? prev.password,
        }))
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthShell
      title="Create Terminal Account"
      subtitle="Register an analyst account for watchlists, alerts, and simulated market research."
      footer={
        <div className="flex items-center justify-between gap-2">
          <span>Already registered?</span>
          <Link
            to="/login"
            className="font-mono text-[11px] text-accent transition-colors hover:text-primary"
          >
            Sign in &rarr;
          </Link>
        </div>
      }
    >
      {apiError && (
        <ErrorBanner
          title="Registration Failed"
          message={apiError}
          onDismiss={() => setApiError(null)}
        />
      )}

      <form onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4">
        <div className="space-y-1.5">
          <label
            htmlFor="register-full-name"
            className="block font-mono text-[11px] font-medium uppercase tracking-wider text-secondary"
          >
            Full Name
          </label>
          <input
            id="register-full-name"
            type="text"
            value={fullName}
            onChange={(event) => setFullName(event.target.value)}
            autoComplete="name"
            placeholder="Aarav Mehta"
            disabled={submitting}
            aria-invalid={errors.fullName ? true : undefined}
            className="w-full border border-hairline bg-canvas px-3 py-2 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
          />
          {errors.fullName && (
            <p className="text-[11px] text-loss">{errors.fullName}</p>
          )}
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="register-email"
            className="block font-mono text-[11px] font-medium uppercase tracking-wider text-secondary"
          >
            Email
          </label>
          <input
            id="register-email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            autoComplete="email"
            placeholder="analyst@institution.in"
            disabled={submitting}
            aria-invalid={errors.email ? true : undefined}
            className="w-full border border-hairline bg-canvas px-3 py-2 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
          />
          {errors.email && (
            <p className="text-[11px] text-loss">{errors.email}</p>
          )}
        </div>

        <PasswordField
          id="register-password"
          label="Password"
          value={password}
          onChange={setPassword}
          autoComplete="new-password"
          placeholder="Minimum 8 characters"
          disabled={submitting}
          error={errors.password}
          hint="8 to 128 characters."
        />

        <PasswordField
          id="register-confirm-password"
          label="Confirm Password"
          value={confirmPassword}
          onChange={setConfirmPassword}
          autoComplete="new-password"
          placeholder="Re-enter password"
          disabled={submitting}
          error={errors.confirmPassword}
        />

        <button
          type="submit"
          disabled={submitting}
          className="w-full border border-accent/60 bg-elevated px-4 py-2 font-mono text-xs font-medium uppercase tracking-wider text-primary transition-colors hover:border-accent hover:bg-accent/15 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting ? 'Creating account...' : 'Create Account'}
        </button>
      </form>
    </AuthShell>
  )
}
