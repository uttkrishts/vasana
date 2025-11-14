import { Clock, Database, Zap, RefreshCw } from 'lucide-react'

interface CacheStatusBadgeProps {
  cached?: boolean
  processingTime?: number
  generatedAt?: string
  onRegenerate?: () => void
  isRegenerating?: boolean
  className?: string
}

export default function CacheStatusBadge({ 
  cached, 
  processingTime, 
  generatedAt,
  onRegenerate,
  isRegenerating = false,
  className = ""
}: CacheStatusBadgeProps) {
  const formatProcessingTime = (time?: number) => {
    if (!time) return null
    if (time < 1) return `${(time * 1000).toFixed(0)}ms`
    if (time < 60) return `${time.toFixed(1)}s`
    return `${(time / 60).toFixed(1)}m`
  }

  const formatGeneratedAt = (timestamp?: string) => {
    if (!timestamp) return null
    try {
      const date = new Date(timestamp)
      return date.toLocaleString()
    } catch {
      return null
    }
  }

  return (
    <div className={`flex items-center gap-2 ${className}`}>
      {/* Cache Status Badge */}
      {cached !== undefined && (
        <div className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium ${
          cached 
            ? 'bg-green-100 text-green-800 border border-green-200' 
            : 'bg-blue-100 text-blue-800 border border-blue-200'
        }`}>
          {cached ? (
            <>
              <Database className="w-3 h-3" />
              Cached
            </>
          ) : (
            <>
              <Zap className="w-3 h-3" />
              Fresh
            </>
          )}
        </div>
      )}

      {/* Processing Time */}
      {processingTime !== undefined && (
        <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-gray-100 text-gray-700 border border-gray-200">
          <Clock className="w-3 h-3" />
          {formatProcessingTime(processingTime)}
        </div>
      )}

      {/* Generated At */}
      {generatedAt && (
        <div className="text-xs text-gray-500">
          Generated: {formatGeneratedAt(generatedAt)}
        </div>
      )}

      {/* Regenerate Button */}
      {onRegenerate && (
        <button
          onClick={onRegenerate}
          disabled={isRegenerating}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium transition-colors ${
            isRegenerating
              ? 'bg-gray-100 text-gray-500 cursor-not-allowed'
              : 'bg-orange-100 text-orange-800 border border-orange-200 hover:bg-orange-200'
          }`}
          title="Force regenerate this content"
        >
          <RefreshCw className={`w-3 h-3 ${isRegenerating ? 'animate-spin' : ''}`} />
          {isRegenerating ? 'Regenerating...' : 'Regenerate'}
        </button>
      )}
    </div>
  )
}
