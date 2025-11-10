import { useState, useEffect, useRef, useCallback } from 'react'
import { api, JobStatusResponse } from '../api/client'

interface UseJobPollingOptions {
  jobId: string | null
  onComplete: (result: any) => void
  onError: (error: string) => void
  pollInterval?: number // milliseconds
}

interface JobPollingState {
  status: string
  progress: number
  message: string
  isPolling: boolean
}

/**
 * Hook for polling job status from Redis queue.
 * 
 * @param options - Polling options
 * @returns Job status state
 */
export function useJobPolling({ jobId, onComplete, onError, pollInterval = 2000 }: UseJobPollingOptions): JobPollingState {
  const [status, setStatus] = useState<string>('queued')
  const [progress, setProgress] = useState<number>(0)
  const [message, setMessage] = useState<string>('Job queued...')
  const [isPolling, setIsPolling] = useState<boolean>(false)
  
  const pollIntervalRef = useRef<number | null>(null)
  const jobIdRef = useRef<string | null>(null)

  const stopPolling = useCallback(() => {
    if (pollIntervalRef.current) {
      clearInterval(pollIntervalRef.current)
      pollIntervalRef.current = null
    }
    setIsPolling(false)
  }, [])

  const pollStatus = useCallback(async (currentJobId: string) => {
    try {
      const response: JobStatusResponse = await api.getJobStatus(currentJobId)
      
      setStatus(response.status)
      setProgress(response.progress || 0)
      setMessage(response.message || 'Processing...')

      // Handle completion
      if (response.status === 'finished') {
        stopPolling()
        if (response.result) {
          onComplete(response.result)
        } else {
          onError('Job completed but no result returned')
        }
      }
      
      // Handle failure
      else if (response.status === 'failed') {
        stopPolling()
        onError(response.error || 'Job failed')
      }
      
      // Handle stopped/canceled
      else if (response.status === 'stopped' || response.status === 'canceled') {
        stopPolling()
        onError(`Job ${response.status}`)
      }
      
    } catch (error) {
      console.error('Error polling job status:', error)
      stopPolling()
      onError(error instanceof Error ? error.message : 'Failed to poll job status')
    }
  }, [stopPolling, onComplete, onError])

  useEffect(() => {
    // Start polling when jobId changes
    if (jobId && jobId !== jobIdRef.current) {
      jobIdRef.current = jobId
      setIsPolling(true)
      setStatus('queued')
      setProgress(0)
      setMessage('Job queued...')
      
      // Initial poll
      pollStatus(jobId)
      
      // Set up polling interval
      pollIntervalRef.current = window.setInterval(() => {
        pollStatus(jobId)
      }, pollInterval)
    }
    
    // Cleanup on unmount
    return () => {
      stopPolling()
    }
  }, [jobId, pollInterval, pollStatus, stopPolling])

  return {
    status,
    progress,
    message,
    isPolling
  }
}
