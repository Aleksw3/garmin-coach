import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { fetchErrors } from '../api'

export function ErrorReport() {
  const errors = useQuery({ queryKey: ['errors'], queryFn: fetchErrors, staleTime: 0 })
  const text = useRef<HTMLTextAreaElement>(null)
  const [copied, setCopied] = useState(false)

  if (errors.isPending) return <p className="text-sm text-muted">Loading…</p>
  if (errors.error) return <p className="text-sm text-critical">{errors.error.message}</p>
  const { report, errors: logged } = errors.data

  const copy = async () => {
    // Browsers only offer navigator.clipboard on https and localhost.
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(report)
    } else {
      text.current?.select()
      document.execCommand('copy')
    }
    setCopied(true)
  }

  return (
    <div>
      <p className="text-sm text-secondary">
        {logged.length === 0
          ? 'The server has logged no errors.'
          : `${logged.length} logged, the latest at ${new Date(logged[0].at).toLocaleString('en-GB', { dateStyle: 'short', timeStyle: 'short' })}.`}
      </p>
      <textarea
        ref={text}
        readOnly
        value={report}
        rows={8}
        className="mt-2 w-full rounded-lg border border-line bg-raised p-2 font-mono text-xs text-secondary"
      />
      <div className="mt-2 flex items-center gap-3">
        <button
          type="button"
          onClick={copy}
          className="rounded-lg border border-line px-3 py-1.5 text-sm text-primary hover:bg-raised"
        >
          Copy report
        </button>
        <button
          type="button"
          onClick={() => {
            setCopied(false)
            void errors.refetch()
          }}
          className="rounded-lg border border-line px-3 py-1.5 text-sm text-primary hover:bg-raised"
        >
          Refresh
        </button>
        {copied && <span className="text-xs text-muted">Copied.</span>}
      </div>
    </div>
  )
}

export function ErrorReportToggle() {
  const [open, setOpen] = useState(false)
  return (
    <details className="text-xs text-muted" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer select-none">Show the error report</summary>
      {open && (
        <div className="mt-2">
          <ErrorReport />
        </div>
      )}
    </details>
  )
}
