"use client"

export function Logo({
  compact = false,
  splash = false,
  login = false,
}: {
  compact?: boolean
  splash?: boolean
  login?: boolean
}) {
  return (
    <div
      className={`logo ${compact ? "compact" : ""} ${
        splash ? "splash-logo" : ""
      } ${login ? "login-logo" : ""}`}
    >
      <img
        src={compact ? "/energiq-mark-light.png" : "/energiq-logo.png"}
        alt="EnergiQ"
      />
    </div>
  )
}
