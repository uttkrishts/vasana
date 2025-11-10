import { useEffect, useState } from 'react'
import { Loader2, CheckCircle2, Sparkles, Brain, Users, FileText, Apple } from 'lucide-react'
import { Card, CardContent } from './ui/Card'
import { api } from '../api/client'

interface ProgressUpdate {
  type: 'progress' | 'content' | 'complete' | 'error' | 'heartbeat' | 'keepalive'
  step?: number
  total_steps?: number
  message: string
  detail?: string
  progress: number
  elapsed_time?: number
  content?: string
}

interface SummaryProgressTrackerProps {
  ticketNumber: number
  onComplete: (summary: string) => void
  onError: (error: string) => void
}

export default function SummaryProgressTracker({ ticketNumber, onComplete, onError }: SummaryProgressTrackerProps) {
  const [progress, setProgress] = useState(0)
  const [currentStep, setCurrentStep] = useState(1)
  const [totalSteps, setTotalSteps] = useState(5)
  const [message, setMessage] = useState('Initializing...')
  const [detail, setDetail] = useState('')
  const [isComplete, setIsComplete] = useState(false)
  const [elapsedTime, setElapsedTime] = useState(0)
  const [summaryContent, setSummaryContent] = useState('')

  useEffect(() => {
    // Use the streaming endpoint for real-time progress updates
    const apiUrl = (import.meta as any).env?.VITE_API_URL || 'http://localhost:8000'
    const streamUrl = `${apiUrl}${api.getStreamingUrl(ticketNumber)}`
    
    let eventSource: EventSource | null = null
    let reconnectAttempts = 0
    const maxReconnectAttempts = 3
    let heartbeatTimeout: number | null = null
    
    const connect = () => {
      eventSource = new EventSource(streamUrl)
      
      // Reset heartbeat on any message
      const resetHeartbeat = () => {
        if (heartbeatTimeout) clearTimeout(heartbeatTimeout)
        // Set timeout to 1 hour - if no message received, assume connection is dead
        heartbeatTimeout = setTimeout(() => {
          console.warn('No heartbeat received, reconnecting...')
          if (eventSource && reconnectAttempts < maxReconnectAttempts) {
            eventSource.close()
            reconnectAttempts++
            setTimeout(connect, 1000)
          }
        }, 3600000) // 1 hour (matches fetch timeout)
      }

      eventSource.onopen = () => {
        console.log('SSE connection opened')
        reconnectAttempts = 0
        resetHeartbeat()
      }

      eventSource.onmessage = (event) => {
        try {
          resetHeartbeat()
          const data: ProgressUpdate = JSON.parse(event.data)

          // Ignore heartbeat/keep-alive messages
          if (data.type === 'heartbeat' || data.type === 'keepalive') {
            return
          }

          switch (data.type) {
            case 'progress':
              setProgress(data.progress)
              setMessage(data.message)
              setDetail(data.detail || '')
              if (data.step) setCurrentStep(data.step)
              if (data.total_steps) setTotalSteps(data.total_steps)
              break

            case 'content':
              setSummaryContent(data.content || '')
              setProgress(data.progress)
              break

            case 'complete':
              setProgress(100)
              setMessage(data.message)
              setIsComplete(true)
              setElapsedTime(data.elapsed_time || 0)
              if (heartbeatTimeout) clearTimeout(heartbeatTimeout)
              setTimeout(() => {
                onComplete(summaryContent)
                eventSource?.close()
              }, 1500)
              break

            case 'error':
              if (heartbeatTimeout) clearTimeout(heartbeatTimeout)
              onError(data.message)
              eventSource?.close()
              break
          }
        } catch (error) {
          console.error('Error parsing SSE data:', error)
        }
      }

      eventSource.onerror = (error) => {
        console.error('SSE error:', error)
        if (heartbeatTimeout) clearTimeout(heartbeatTimeout)
        
        // Only reconnect if we haven't completed and haven't exceeded max attempts
        if (!isComplete && reconnectAttempts < maxReconnectAttempts) {
          reconnectAttempts++
          console.log(`Reconnecting... (attempt ${reconnectAttempts}/${maxReconnectAttempts})`)
          setDetail(`Reconnecting... (attempt ${reconnectAttempts}/${maxReconnectAttempts})`)
          eventSource?.close()
          setTimeout(connect, 2000 * reconnectAttempts) // Exponential backoff
        } else {
          onError('Connection lost. Please try again.')
          eventSource?.close()
        }
      }
    }
    
    connect()

    return () => {
      if (heartbeatTimeout) clearTimeout(heartbeatTimeout)
      eventSource?.close()
    }
  }, [ticketNumber, onComplete, onError, summaryContent, isComplete])

  const getStepIcon = () => {
    if (isComplete) return <CheckCircle2 className="w-6 h-6 text-green-500 animate-bounce-once" />
    
    if (progress < 20) return <Loader2 className="w-6 h-6 text-blue-500 animate-spin" />
    if (progress < 40) return <FileText className="w-6 h-6 text-purple-500 animate-pulse" />
    if (progress < 60) return <Brain className="w-6 h-6 text-indigo-500 animate-pulse" />
    if (progress < 80) return <Users className="w-6 h-6 text-blue-600 animate-pulse" />
    return <Apple className="w-6 h-6 text-green-600 animate-pulse" />
  }

  const getProgressColor = () => {
    if (isComplete) return 'bg-gradient-to-r from-green-500 to-emerald-500'
    if (progress < 40) return 'bg-gradient-to-r from-blue-500 to-indigo-500'
    if (progress < 70) return 'bg-gradient-to-r from-purple-500 to-pink-500'
    return 'bg-gradient-to-r from-green-500 to-teal-500'
  }

  return (
    <Card className="shadow-lg border-2 border-blue-100 overflow-hidden">
      <CardContent className="p-6">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            {getStepIcon()}
            <div>
              <h3 className="text-lg font-semibold text-gray-900">
                {isComplete ? 'Summary Complete!' : 'Generating Clinical Summary'}
              </h3>
              <p className="text-sm text-gray-500">
                Ticket #{ticketNumber}
              </p>
            </div>
          </div>
          {isComplete && (
            <div className="flex items-center gap-2 text-sm font-medium text-green-600">
              <Sparkles className="w-4 h-4" />
              {elapsedTime.toFixed(1)}s
            </div>
          )}
        </div>

        {/* Progress Bar */}
        <div className="mb-6">
          <div className="flex items-center justify-between mb-2">
            <span className="text-sm font-medium text-gray-700">
              Step {currentStep} of {totalSteps}
            </span>
            <span className="text-sm font-semibold text-blue-600">
              {progress}%
            </span>
          </div>
          <div className="h-3 bg-gray-200 rounded-full overflow-hidden shadow-inner">
            <div
              className={`h-full ${getProgressColor()} transition-all duration-500 ease-out relative overflow-hidden`}
              style={{ width: `${progress}%` }}
            >
              {/* Shimmer effect */}
              <div className="absolute inset-0 shimmer"></div>
            </div>
          </div>
        </div>

        {/* Status Message */}
        <div className="space-y-2">
          <div className="flex items-start gap-3">
            <div className="mt-0.5">
              {isComplete ? (
                <CheckCircle2 className="w-5 h-5 text-green-500" />
              ) : (
                <Loader2 className="w-5 h-5 text-blue-500 animate-spin" />
              )}
            </div>
            <div className="flex-1">
              <p className="text-base font-medium text-gray-900 animate-fade-in">
                {message}
              </p>
              {detail && (
                <p className="text-sm text-gray-600 mt-1 animate-fade-in">
                  {detail}
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Progress Steps Visual */}
        <div className="mt-6 grid grid-cols-5 gap-2">
          {[1, 2, 3, 4, 5].map((step) => (
            <div
              key={step}
              className={`h-2 rounded-full transition-all duration-300 ${
                step <= currentStep
                  ? 'bg-blue-500 scale-110'
                  : 'bg-gray-200 scale-100'
              }`}
            />
          ))}
        </div>

        {/* Completion Celebration */}
        {isComplete && (
          <div className="mt-6 p-4 bg-gradient-to-r from-green-50 to-emerald-50 border border-green-200 rounded-lg animate-fade-in">
            <div className="flex items-center gap-3">
              <Sparkles className="w-6 h-6 text-green-600 animate-pulse" />
              <div>
                <p className="font-semibold text-green-900">
                  Clinical Summary Ready!
                </p>
                <p className="text-sm text-green-700">
                  Your comprehensive health assessment is now available
                </p>
              </div>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
