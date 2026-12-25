import { useState } from 'react'

interface PasswordFieldProps {
  id: string
  label: string
  value: string
  onChange: (value: string) => void
  autoComplete: string
  placeholder?: string
  disabled?: boolean
  error?: string
  hint?: string
}

export function PasswordField({
  id,
  label,
  value,
  onChange,
  autoComplete,
  placeholder,
  disabled = false,
  error,
  hint,
}: PasswordFieldProps) {
  const [visible, setVisible] = useState(false)

  return (
    <div className="space-y-1.5">
      <label
        htmlFor={id}
        className="block font-mono text-[11px] font-medium uppercase tracking-wider text-secondary"
      >
        {label}
      </label>
      <div className="flex border border-hairline bg-canvas focus-within:border-accent">
        <input
          id={id}
          type={visible ? 'text' : 'password'}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          autoComplete={autoComplete}
          placeholder={placeholder}
          disabled={disabled}
          aria-invalid={error ? true : undefined}
          className="min-w-0 flex-1 bg-transparent px-3 py-2 text-xs text-primary placeholder:text-secondary/60 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
        />
        <button
          type="button"
          onClick={() => setVisible((prev) => !prev)}
          disabled={disabled}
          aria-label={visible ? `Hide ${label}` : `Show ${label}`}
          className="shrink-0 border-l border-hairline bg-elevated px-2.5 font-mono text-[10px] uppercase tracking-wider text-secondary transition-colors hover:text-primary disabled:cursor-not-allowed disabled:opacity-60"
        >
          {visible ? 'Hide' : 'Show'}
        </button>
      </div>
      {error ? (
        <p className="text-[11px] text-loss">{error}</p>
      ) : (
        hint && <p className="text-[11px] text-secondary">{hint}</p>
      )}
    </div>
  )
}
