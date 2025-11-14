import { useEffect, useState } from 'react'
import { Loader2, CheckCircle2, FileText, FolderOpen, Brain, TrendingUp, Sparkles } from 'lucide-react'
import { Card, CardContent } from './ui/Card'
import { api } from '../api/client'

interface ProgressUpdate {
  type: 'progress' | 'complete' | 'error' | 'heartbeat' | 'keepalive'
  step?: number
  total_steps?: number
  message: string
  detail?: string
  progress: number
  elapsed_time?: number
  result?: {
    overall_analysis: string
    assessment_analyses: Array<{
      assessment_type: string
      assessment_name: string
      analysis: string
      ticket_count: number
    }>
  }
}

interface HistoricalAnalysisProgressTrackerProps {
  userId: string
  onComplete: (result: any) => void
  onError: (error: string) => void
}

export default function HistoricalAnalysisProgressTracker({ 
  userId, 
  onComplete, 
  onError 
}: HistoricalAnalysisProgressTrackerProps) {
  const [progress, setProgress] = useState(0)
  const [currentStep, setCurrentStep] = useState(0)
  const [totalSteps, setTotalSteps] = useState(5)
  const [message, setMessage] = useState('Initializing...')
  const [detail, setDetail] = useState('')
  const [isComplete, setIsComplete] = useState(false)
  const [elapsedTime, setElapsedTime] = useState(0)

  useEffect(() => {
    // Use the streaming endpoint for real-time progress updates
    const apiUrl = (import.meta as any).env?.VITE_API_URL || 'http://localhost:8000'
    const streamUrl = `${apiUrl}${api.getHistoricalAnalysisStreamUrl(userId)}`
    
    let eventSource: EventSource | null = null
    let reconnectAttempts = 0
    const maxReconnectAttempts = 3
    let heartbeatTimeout: number | null = null
    
    const connect = () => {
      eventSource = new EventSource(streamUrl)
      
      // Reset heartbeat on any message
      // const resetHeartbeat = () => {
      //   if (heartbeatTimeout) clearTimeout(heartbeatTimeout)
      //   // Set timeout to 1 hour - if no message received, assume connection is dead
      //   heartbeatTimeout = setTimeout(() => {
      //     console.warn('No heartbeat received, reconnecting...')
      //     if (eventSource && reconnectAttempts < maxReconnectAttempts) {
      //       eventSource.close()
      //       reconnectAttempts++
      //       setTimeout(connect, 1000)
      //     }
      //   }, 3600000) // 1 hour (matches fetch timeout)
      // }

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
              if (data.step !== undefined) setCurrentStep(data.step)
              if (data.total_steps) setTotalSteps(data.total_steps)
              break

            case 'complete':
              setProgress(100)
              setMessage(data.message)
              setIsComplete(true)
              setElapsedTime(data.elapsed_time || 0)
              if (heartbeatTimeout) clearTimeout(heartbeatTimeout)
              setTimeout(() => {
                onComplete(data.result)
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
  }, [userId, onComplete, onError, isComplete])

  const getStepIcon = () => {
    if (isComplete) return <CheckCircle2 className="w-6 h-6 text-green-500 animate-bounce-once" />
    
    if (progress < 20) return <FileText className="w-6 h-6 text-blue-500 animate-spin" />
    if (progress < 40) return <FolderOpen className="w-6 h-6 text-purple-500 animate-pulse" />
    if (progress < 70) return <Brain className="w-6 h-6 text-indigo-500 animate-pulse" />
    if (progress < 90) return <TrendingUp className="w-6 h-6 text-green-500 animate-pulse" />
    return <Sparkles className="w-6 h-6 text-yellow-500 animate-pulse" />
  }

  const getProgressColor = () => {
    if (isComplete) return 'bg-gradient-to-r from-green-500 to-emerald-500'
    if (progress < 30) return 'bg-gradient-to-r from-blue-500 to-indigo-500'
    if (progress < 60) return 'bg-gradient-to-r from-purple-500 to-pink-500'
    return 'bg-gradient-to-r from-green-500 to-teal-500'
  }

  return (
    <Card className={`shadow-lg ${isComplete ? 'bg-green-50 border-green-200' : 'bg-white'} animate-fade-in`}>
      <CardContent className="pt-6">
        <div className="space-y-4">
          {/* Header */}
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              {getStepIcon()}
              <div>
                <h3 className="font-semibold text-lg">
                  {isComplete ? 'Historical Analysis Complete!' : 'Analyzing Health Trends'}
                </h3>
                <p className="text-sm text-gray-600">
                  User ID: {userId}
                  {elapsedTime > 0 && ` • ${elapsedTime.toFixed(1)}s`}
                </p>
              </div>
            </div>
            <div className="text-2xl font-bold text-blue-600">
              {progress}%
            </div>
          </div>

          {/* Progress Bar */}
          <div className="relative">
            <div className="h-3 bg-gray-200 rounded-full overflow-hidden">
              <div 
                className={`h-full transition-all duration-500 ease-out shimmer ${getProgressColor()}`}
                style={{ width: `${progress}%` }}
              />
            </div>
          </div>

          {/* Step Indicators */}
          <div className="flex justify-between items-center px-1">
            {Array.from({ length: totalSteps }, (_, i) => i + 1).map((step) => (
              <div
                key={step}
                className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-semibold transition-all duration-300 ${
                  step <= currentStep
                    ? 'bg-blue-600 text-white scale-110'
                    : 'bg-gray-300 text-gray-600'
                }`}
              >
                {step}
              </div>
            ))}
          </div>

          {/* Status Messages */}
          <div className="space-y-2 animate-fade-in">
            <div className="flex items-start gap-2">
              <Loader2 className={`w-5 h-5 mt-0.5 ${isComplete ? 'text-green-500' : 'text-blue-500 animate-spin'}`} />
              <div className="flex-1">
                <p className="font-medium text-gray-900">{message}</p>
                {detail && (
                  <p className="text-sm text-gray-600 mt-1">{detail}</p>
                )}
              </div>
            </div>
          </div>

          {/* Completion Message */}
          {isComplete && (
            <div className="mt-4 p-4 bg-green-100 border border-green-300 rounded-lg animate-bounce-once">
              <div className="flex items-center gap-2">
                <Sparkles className="w-5 h-5 text-green-600" />
                <p className="text-green-800 font-medium">
                  ✨ Historical Analysis Ready!
                </p>
              </div>
              <p className="text-sm text-green-700 mt-1">
                Your comprehensive health trend analysis is now available
              </p>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
