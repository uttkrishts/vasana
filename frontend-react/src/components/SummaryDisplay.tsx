import { useState } from 'react'
import { FileText, Copy, Download, CheckCircle2, FileDown, RefreshCw } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkBreaks from 'remark-breaks'
import { Button } from './ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from './ui/Card'
import { api } from '../api/client'
import CacheStatusBadge from './CacheStatusBadge'

interface SummaryDisplayProps {
  summary: string
  ticketNumber: number
  cached?: boolean
  processingTime?: number
  generatedAt?: string
  onRegenerate?: () => void
  isRegenerating?: boolean
}

export default function SummaryDisplay({ 
  summary, 
  ticketNumber, 
  cached, 
  processingTime, 
  generatedAt, 
  onRegenerate, 
  isRegenerating = false 
}: SummaryDisplayProps) {
  const [copied, setCopied] = useState(false)
  const [downloadingLab, setDownloadingLab] = useState(false)
  const [labError, setLabError] = useState<string | null>(null)

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(summary)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch (error) {
      console.error('Failed to copy:', error)
    }
  }

  const handleDownload = () => {
    const blob = new Blob([summary], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `health-summary-${ticketNumber}.txt`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  }

  const handleDownloadLabReport = async () => {
    setDownloadingLab(true)
    setLabError(null)
    try {
      await api.downloadLabReport(ticketNumber)
    } catch (error) {
      console.error('Failed to download lab report:', error)
      setLabError(error instanceof Error ? error.message : 'Failed to download lab report')
      setTimeout(() => setLabError(null), 5000)
    } finally {
      setDownloadingLab(false)
    }
  }

  return (
    <Card className="shadow-lg">
      <CardHeader>
        <div className="flex items-start justify-between mb-4">
          <CardTitle className="flex items-center gap-2">
            <FileText className="w-6 h-6 text-blue-600" />
            Clinical Summary - Ticket #{ticketNumber}
          </CardTitle>
          <CacheStatusBadge
            cached={cached}
            processingTime={processingTime}
            generatedAt={generatedAt}
            onRegenerate={onRegenerate}
            isRegenerating={isRegenerating}
          />
        </div>
        <div className="flex items-center justify-end">
          <div className="flex gap-2">
            <Button 
              onClick={handleDownloadLabReport}
              variant="outline"
              size="sm"
              className="gap-2"
              disabled={downloadingLab}
            >
              <FileDown className="w-4 h-4" />
              {downloadingLab ? 'Downloading...' : 'Lab Report'}
            </Button>
            <Button 
              onClick={handleCopy}
              variant="outline"
              size="sm"
              className="gap-2"
            >
              {copied ? (
                <>
                  <CheckCircle2 className="w-4 h-4" />
                  Copied!
                </>
              ) : (
                <>
                  <Copy className="w-4 h-4" />
                  Copy
                </>
              )}
            </Button>
            <Button 
              onClick={handleDownload}
              variant="outline"
              size="sm"
              className="gap-2"
            >
              <Download className="w-4 h-4" />
              Download
            </Button>
          </div>
        </div>
        {labError && (
          <div className="mt-3 text-sm text-red-600 bg-red-50 border border-red-200 rounded px-3 py-2">
            {labError}
          </div>
        )}
      </CardHeader>
      <CardContent>
        <div className="bg-gray-50 rounded-lg p-6 max-h-[600px] overflow-y-auto prose prose-sm max-w-none">
          <ReactMarkdown 
            remarkPlugins={[remarkGfm, remarkBreaks]}
            className="text-gray-800"
            components={{
              h1: ({node, ...props}) => <h1 className="text-2xl font-bold mt-6 mb-4 text-gray-900" {...props} />,
              h2: ({node, ...props}) => <h2 className="text-xl font-semibold mt-5 mb-3 text-gray-900" {...props} />,
              h3: ({node, ...props}) => <h3 className="text-lg font-semibold mt-4 mb-2 text-gray-800" {...props} />,
              p: ({node, ...props}) => <p className="mb-3 leading-relaxed whitespace-pre-wrap" {...props} />,
              ul: ({node, ...props}) => <ul className="list-disc list-outside ml-6 mb-3 space-y-2" {...props} />,
              ol: ({node, ...props}) => <ol className="list-decimal list-outside ml-6 mb-3 space-y-2" {...props} />,
              li: ({node, ...props}) => <li className="ml-0 leading-relaxed" {...props} />,
              strong: ({node, ...props}) => <strong className="font-semibold text-gray-900" {...props} />,
              em: ({node, ...props}) => <em className="italic" {...props} />,
              code: ({node, inline, ...props}: any) => 
                inline ? (
                  <code className="bg-gray-200 px-1.5 py-0.5 rounded text-sm font-mono" {...props} />
                ) : (
                  <code className="block bg-gray-200 p-3 rounded text-sm font-mono overflow-x-auto" {...props} />
                ),
              blockquote: ({node, ...props}) => <blockquote className="border-l-4 border-blue-500 pl-4 italic my-3" {...props} />,
              table: ({node, ...props}) => <table className="min-w-full border-collapse border border-gray-300 my-3" {...props} />,
              th: ({node, ...props}) => <th className="border border-gray-300 px-3 py-2 bg-gray-100 font-semibold" {...props} />,
              td: ({node, ...props}) => <td className="border border-gray-300 px-3 py-2" {...props} />,
            }}
          >
            {summary}
          </ReactMarkdown>
        </div>
      </CardContent>
    </Card>
  )
}
