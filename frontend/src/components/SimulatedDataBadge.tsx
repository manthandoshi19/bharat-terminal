export function SimulatedDataBadge() {
  return (
    <span
      className="inline-flex items-center gap-1.5 border border-warning/40 bg-warning/10 px-2 py-0.5 font-mono text-[10px] font-medium tracking-wider text-warning"
      title="All prototype market data is simulated. Not live market data."
    >
      <span className="size-1.5 rounded-full bg-warning" aria-hidden="true" />
      SIMULATED DATA
    </span>
  )
}
