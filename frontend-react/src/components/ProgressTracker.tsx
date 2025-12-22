import { useEffect, useState } from 'react'
import { CheckCircle2, XCircle, Loader2 } from 'lucide-react'
import { api, JobStatusResponse } from '../api/client'
import { Card } from './ui/Card'

interface ProgressTrackerProps {
  jobId: string | null
  onComplete: (result: any) => void
  onError?: (error: string) => void
}

export function ProgressTracker({
  jobId,
  onComplete,
  onError,
}: ProgressTrackerProps) {
  const [status, setStatus] = useState<JobStatusResponse | null>(null)

  useEffect(() => {
    // If there's no jobId, clear the status and do nothing.
    if (!jobId) {
      setStatus(null)
      return
    }

    // Immediately show a queued placeholder so the UI appears right away
    setStatus({
      job_id: jobId,
      status: 'queued',
      message: 'Queued - waiting to start',
      progress: 0,
    })

    let interval: ReturnType<typeof setInterval> | null = null
    let cancelled = false

    const poll = async () => {
      try {
        const res = await api.getJobStatus(jobId)
        if (cancelled) return
        setStatus(res)

        if (res.status === 'completed') {
          if (interval) clearInterval(interval)
          onComplete(res.result)
        } else if (res.status === 'failed') {
          if (interval) clearInterval(interval)
          onError?.(res.error || 'Job failed')
        }
      } catch (err: any) {
        // stop polling on error and surface it
        if (interval) clearInterval(interval)
        onError?.(err?.message || 'Failed to poll job status')
        setStatus(prev => ({
          ...(prev ?? {
            job_id: jobId,
            status: 'failed',
            message: 'Failed to poll job status',
            progress: 0,
          }),
          message: err?.message || 'Failed to poll job status',
          status: 'failed',
        }))
      }
    }

    // Run first poll immediately, then every 2s
    poll()
    interval = setInterval(poll, 2000)

    return () => {
      cancelled = true
      if (interval) clearInterval(interval)
    }
  }, [jobId, onComplete, onError])

  // If still no status (shouldn't happen because we set a queued placeholder),
  // return null to avoid rendering an empty card.
  if (!status) return null

  const progress = typeof status.progress === 'number' ? status.progress : 0

  return (
    <Card className="p-4 mt-4">
      <div className="flex items-center gap-3">
        {status.status === 'completed' ? (
          <CheckCircle2 className="text-green-600" />
        ) : status.status === 'failed' ? (
          <XCircle className="text-red-600" />
        ) : (
          <Loader2 className="animate-spin" />
        )}

        <div className="flex-1">
          <p className="font-medium">{status.message}</p>
          <div className="w-full bg-gray-200 h-2 rounded mt-2">
            <div
              className="bg-blue-600 h-2 rounded transition-all"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>

        <span className="text-sm">{progress}%</span>
      </div>
    </Card>
  )
}
