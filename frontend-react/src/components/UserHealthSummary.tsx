import { useState, useCallback } from 'react'
import { CheckCircle2, XCircle, Loader2, User, TrendingUp, FileText, Calendar, Activity, RefreshCw } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkBreaks from 'remark-breaks'
import { Button } from './ui/Button'
import { Input } from './ui/Input'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './ui/Card'
import { api, UserSummaryResponse } from '../api/client'
import { useJobPolling } from '../hooks/useJobPolling'
import HistoricalChatInterface from './HistoricalChatInterface'
import CacheStatusBadge from './CacheStatusBadge'

export default function UserHealthSummary() {
  const [userId, setUserId] = useState('')
  const [validationMessage, setValidationMessage] = useState<{ type: 'success' | 'error' | 'info', text: string } | null>(null)
  const [isValidating, setIsValidating] = useState(false)
  const [isValid, setIsValid] = useState(false)
  const [isGenerating, setIsGenerating] = useState(false)
  const [isGeneratingHistorical, setIsGeneratingHistorical] = useState(false)
  const [userSummary, setUserSummary] = useState<UserSummaryResponse | null>(null)
  const [ticketCount, setTicketCount] = useState<number>(0)
  const [historicalJobId, setHistoricalJobId] = useState<string | null>(null)
  const [isRegeneratingSummary, setIsRegeneratingSummary] = useState(false)
  const [isRegeneratingHistorical, setIsRegeneratingHistorical] = useState(false)

  // Handler callbacks (defined before hook to avoid dependency issues)
  const handleHistoricalComplete = useCallback((result: any) => {
    // Update the user summary with historical analysis
    if (result) {
      setUserSummary(prev => {
        if (prev) {
          return {
            ...prev,
            historical_analysis: result.overall_analysis,
            assessment_analyses: result.assessment_analyses
          }
        } else {
          // If no summary yet, create one with just historical data
          return {
            user_id: result.user_id,
            latest_ticket: result.latest_ticket,
            total_tickets: result.total_tickets,
            summary: '',
            historical_analysis: result.overall_analysis,
            assessment_analyses: result.assessment_analyses,
            status: 'success'
          }
        }
      })
      setValidationMessage({ 
        type: 'success', 
        text: '✓ Historical analysis generated successfully!' 
      })
    }
    setIsGeneratingHistorical(false)
    setHistoricalJobId(null)
  }, [])

  const handleHistoricalError = useCallback((error: string) => {
    setValidationMessage({ 
      type: 'error', 
      text: error
    })
    setIsGeneratingHistorical(false)
    setHistoricalJobId(null)
  }, [])

  // Use job polling hook for historical analysis
  const { progress: historicalProgress, message: historicalMessage } = useJobPolling({
    jobId: historicalJobId,
    onComplete: handleHistoricalComplete,
    onError: handleHistoricalError,
    pollInterval: 2000 // Poll every 2 seconds
  })

  const handleValidate = async () => {
    if (!userId.trim()) {
      setValidationMessage({ type: 'error', text: 'Please enter a member ID' })
      return
    }

    setIsValidating(true)
    setValidationMessage({ type: 'info', text: 'Validating member...' })

    try {
      const result = await api.validateUser(userId.trim())
      
      if (result.is_valid) {
        setValidationMessage({ 
          type: 'success', 
          text: `✓ Member found with ${result.ticket_count} ticket(s)` 
        })
        setIsValid(true)
        setTicketCount(result.ticket_count)
      } else {
        setValidationMessage({ 
          type: 'error', 
          text: `✗ ${result.message}. Please check the member ID.` 
        })
        setIsValid(false)
      }
    } catch (error) {
      setValidationMessage({ 
        type: 'error', 
        text: `Error validating member: ${error instanceof Error ? error.message : 'Unknown error'}` 
      })
      setIsValid(false)
    } finally {
      setIsValidating(false)
    }
  }

  const handleGenerate = async () => {
    if (!userId.trim()) {
      setValidationMessage({ type: 'error', text: 'Please enter a member ID' })
      return
    }

    setIsGenerating(true)
    setValidationMessage({ 
      type: 'info', 
      text: 'Generating health summary... This may take 1-2 minutes.' 
    })

    try {
      const result = await api.generateUserSummary(userId.trim())
      setUserSummary(result)
      setValidationMessage({ 
        type: 'success', 
        text: '✓ Health summary generated successfully!' 
      })
    } catch (error) {
      setValidationMessage({ 
        type: 'error', 
        text: `Error: ${error instanceof Error ? error.message : 'Unknown error'}` 
      })
    } finally {
      setIsGenerating(false)
    }
  }

  const handleGenerateHistorical = async () => {
    if (!userId.trim()) {
      setValidationMessage({ type: 'error', text: 'Please enter a member ID' })
      return
    }

    setIsGeneratingHistorical(true)
    setValidationMessage({ type: 'info', text: 'Submitting historical analysis job...' })

    try {
      const jobResponse = await api.submitHistoricalJob(userId.trim())
      setHistoricalJobId(jobResponse.job_id)
      setValidationMessage({ type: 'info', text: 'Job submitted. Processing...' })
    } catch (error) {
      setValidationMessage({ 
        type: 'error', 
        text: `Failed to submit job: ${error instanceof Error ? error.message : 'Unknown error'}` 
      })
      setIsGeneratingHistorical(false)
    }
  }

  const handleCopy = (text: string, label: string) => {
    navigator.clipboard.writeText(text)
    alert(`${label} copied to clipboard!`)
  }

  const handleRegenerateSummary = async () => {
    if (!userId.trim()) return

    setIsRegeneratingSummary(true)
    setValidationMessage({ 
      type: 'info', 
      text: 'Regenerating health summary... This may take 1-2 minutes.' 
    })

    try {
      const result = await api.generateUserSummary(userId.trim(), true) // Force regenerate
      setUserSummary(result)
      setValidationMessage({ 
        type: 'success', 
        text: '✓ Health summary regenerated successfully!' 
      })
    } catch (error) {
      setValidationMessage({ 
        type: 'error', 
        text: `Error: ${error instanceof Error ? error.message : 'Unknown error'}` 
      })
    } finally {
      setIsRegeneratingSummary(false)
    }
  }

  const handleRegenerateHistorical = async () => {
    if (!userId.trim()) return

    setIsRegeneratingHistorical(true)
    setValidationMessage({ 
      type: 'info', 
      text: 'Regenerating historical analysis... This may take several minutes.' 
    })

    try {
      const result = await api.generateHistoricalAnalysis(userId.trim(), true) // Force regenerate
      setUserSummary(prev => {
        if (prev) {
          return {
            ...prev,
            historical_analysis: result.historical_analysis,
            assessment_analyses: result.assessment_analyses
          }
        }
        return result
      })
      setValidationMessage({ 
        type: 'success', 
        text: '✓ Historical analysis regenerated successfully!' 
      })
    } catch (error) {
      setValidationMessage({ 
        type: 'error', 
        text: `Error: ${error instanceof Error ? error.message : 'Unknown error'}` 
      })
    } finally {
      setIsRegeneratingHistorical(false)
    }
  }

  return (
    <div className="space-y-6">
      {/* Input Card */}
      <Card className="shadow-lg">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <User className="w-6 h-6 text-blue-600" />
            Enter Member ID
          </CardTitle>
          <CardDescription>
            Enter a member/patient ID to generate a comprehensive health summary with historical analysis
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex gap-3">
            <Input
              type="text"
              placeholder="e.g., 12345"
              value={userId}
              onChange={(e) => {
                setUserId(e.target.value)
                setIsValid(false)
                setValidationMessage(null)
                setUserSummary(null)
              }}
              onKeyPress={(e) => e.key === 'Enter' && handleValidate()}
              className="flex-1"
              disabled={isGenerating}
            />
            <Button 
              onClick={handleValidate} 
              variant="outline"
              disabled={isValidating || isGenerating}
              className="min-w-[100px]"
            >
              {isValidating ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Validating
                </>
              ) : (
                'Validate'
              )}
            </Button>
            <Button 
              onClick={handleGenerate}
              disabled={!isValid || isGenerating}
              className="min-w-[180px]"
            >
              {isGenerating ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Generating...
                </>
              ) : (
                'Generate Summary'
              )}
            </Button>
          </div>

          {validationMessage && (
            <div className={`p-4 rounded-lg flex items-start gap-3 ${
              validationMessage.type === 'success' ? 'bg-green-50 text-green-900 border border-green-200' :
              validationMessage.type === 'error' ? 'bg-red-50 text-red-900 border border-red-200' :
              'bg-blue-50 text-blue-900 border border-blue-200'
            }`}>
              {validationMessage.type === 'success' ? (
                <CheckCircle2 className="w-5 h-5 mt-0.5 flex-shrink-0" />
              ) : validationMessage.type === 'error' ? (
                <XCircle className="w-5 h-5 mt-0.5 flex-shrink-0" />
              ) : (
                <Loader2 className="w-5 h-5 mt-0.5 flex-shrink-0 animate-spin" />
              )}
              <p className="text-sm font-medium">{validationMessage.text}</p>
            </div>
          )}
        </CardContent>
      </Card>

      {/* User Info Card */}
      {userSummary && (
        <Card className="shadow-lg bg-gradient-to-br from-blue-50 to-indigo-50">
          <CardContent className="pt-6">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="flex items-center gap-3">
                <div className="p-3 bg-blue-100 rounded-lg">
                  <User className="w-6 h-6 text-blue-600" />
                </div>
                <div>
                  <p className="text-sm text-gray-600">Member ID</p>
                  <p className="text-lg font-semibold">{userSummary.user_id}</p>
                </div>
              </div>
              
              <div className="flex items-center gap-3">
                <div className="p-3 bg-green-100 rounded-lg">
                  <FileText className="w-6 h-6 text-green-600" />
                </div>
                <div>
                  <p className="text-sm text-gray-600">Latest Ticket</p>
                  <p className="text-lg font-semibold">{userSummary.latest_ticket}</p>
                </div>
              </div>
              
              <div className="flex items-center gap-3">
                <div className="p-3 bg-purple-100 rounded-lg">
                  <Calendar className="w-6 h-6 text-purple-600" />
                </div>
                <div>
                  <p className="text-sm text-gray-600">Total Assessments</p>
                  <p className="text-lg font-semibold">{userSummary.total_tickets}</p>
                </div>
              </div>
              
              <div className="flex items-center gap-3">
                <div className="p-3 bg-orange-100 rounded-lg">
                  <Activity className="w-6 h-6 text-orange-600" />
                </div>
                <div>
                  <p className="text-sm text-gray-600">Status</p>
                  <p className="text-lg font-semibold text-green-600">Active</p>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Latest Summary Card */}
      {userSummary && (
        <Card className="shadow-lg">
          <CardHeader className="bg-gradient-to-r from-blue-50 to-indigo-50">
            <div className="flex items-start justify-between">
              <div>
                <CardTitle className="flex items-center gap-2">
                  <FileText className="w-6 h-6 text-blue-600" />
                  Latest Health Summary
                </CardTitle>
                <CardDescription>
                  Comprehensive health assessment from ticket #{userSummary.latest_ticket}
                </CardDescription>
              </div>
              <CacheStatusBadge
                cached={userSummary.cached}
                processingTime={userSummary.processing_time}
                generatedAt={userSummary.generated_at}
                onRegenerate={handleRegenerateSummary}
                isRegenerating={isRegeneratingSummary}
              />
            </div>
          </CardHeader>
          <CardContent className="pt-6">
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
                {userSummary.summary}
              </ReactMarkdown>
            </div>
            
            <div className="mt-6 flex gap-3">
              <Button
                onClick={() => handleCopy(userSummary.summary, 'Summary')}
                variant="outline"
                className="flex items-center gap-2"
              >
                <FileText className="w-4 h-4" />
                Copy Summary
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Assessment-wise Analysis */}
      {userSummary && userSummary.assessment_analyses && userSummary.assessment_analyses.length > 0 && (
        <Card className="shadow-lg border-2 border-purple-100">
          <CardHeader className="bg-gradient-to-r from-purple-50 to-pink-50">
            <CardTitle className="flex items-center gap-2">
              <Activity className="w-6 h-6 text-purple-600" />
              Assessment-Wise Historical Analysis
            </CardTitle>
            <CardDescription>
              Longitudinal trends for each assessment type ({userSummary.assessment_analyses.length} assessment{userSummary.assessment_analyses.length > 1 ? 's' : ''})
            </CardDescription>
          </CardHeader>
          <CardContent className="pt-6 space-y-6">
            {userSummary.assessment_analyses.map((assessment) => (
              <div key={assessment.assessment_type} className="border-b last:border-b-0 pb-6 last:pb-0">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <span className="px-3 py-1 bg-purple-100 text-purple-800 rounded-full text-sm font-semibold">
                      {assessment.assessment_name}
                    </span>
                    <span className="text-xs text-gray-500">
                      {assessment.ticket_count} visit{assessment.ticket_count > 1 ? 's' : ''}
                    </span>
                  </div>
                  <Button
                    onClick={() => handleCopy(assessment.analysis, `${assessment.assessment_name} Analysis`)}
                    variant="outline"
                    size="sm"
                    className="flex items-center gap-2"
                  >
                    <FileText className="w-3 h-3" />
                    Copy
                  </Button>
                </div>
                <div className="bg-gray-50 rounded-lg p-4 max-h-[400px] overflow-y-auto prose prose-sm max-w-none">
                  <ReactMarkdown 
                    remarkPlugins={[remarkGfm, remarkBreaks]}
                    className="text-gray-800"
                    components={{
                      h1: ({node, ...props}) => <h1 className="text-xl font-bold mt-4 mb-3 text-gray-900" {...props} />,
                      h2: ({node, ...props}) => <h2 className="text-lg font-semibold mt-3 mb-2 text-gray-900" {...props} />,
                      h3: ({node, ...props}) => <h3 className="text-base font-semibold mt-2 mb-2 text-gray-800" {...props} />,
                      p: ({node, ...props}) => <p className="mb-2 leading-relaxed whitespace-pre-wrap" {...props} />,
                      ul: ({node, ...props}) => <ul className="list-disc list-outside ml-6 mb-2 space-y-1" {...props} />,
                      ol: ({node, ...props}) => <ol className="list-decimal list-outside ml-6 mb-2 space-y-1" {...props} />,
                      li: ({node, ...props}) => <li className="ml-0 leading-relaxed" {...props} />,
                      strong: ({node, ...props}) => <strong className="font-semibold text-gray-900" {...props} />,
                      em: ({node, ...props}) => <em className="italic" {...props} />,
                      code: ({node, inline, ...props}: any) => 
                        inline ? (
                          <code className="bg-gray-200 px-1.5 py-0.5 rounded text-sm font-mono" {...props} />
                        ) : (
                          <code className="block bg-gray-200 p-3 rounded text-sm font-mono overflow-x-auto" {...props} />
                        ),
                      blockquote: ({node, ...props}) => <blockquote className="border-l-4 border-purple-500 pl-4 italic my-2" {...props} />,
                      table: ({node, ...props}) => <table className="min-w-full border-collapse border border-gray-300 my-2" {...props} />,
                      th: ({node, ...props}) => <th className="border border-gray-300 px-3 py-2 bg-gray-100 font-semibold" {...props} />,
                      td: ({node, ...props}) => <td className="border border-gray-300 px-3 py-2" {...props} />,
                    }}
                  >
                    {assessment.analysis}
                  </ReactMarkdown>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Historical Analysis Card */}
      {isValid && (
        <Card className="shadow-lg border-2 border-indigo-100">
          <CardHeader className="bg-gradient-to-r from-indigo-50 to-purple-50">
            <div className="flex items-start justify-between">
              <div>
                <CardTitle className="flex items-center gap-2">
                  <TrendingUp className="w-6 h-6 text-indigo-600" />
                  Historical Health Analysis
                </CardTitle>
                <CardDescription>
                  Longitudinal health trends and changes over {userSummary?.total_tickets || ticketCount} assessment(s)
                </CardDescription>
              </div>
              {userSummary?.historical_analysis && (
                <CacheStatusBadge
                  cached={userSummary.cached}
                  processingTime={userSummary.processing_time}
                  generatedAt={userSummary.generated_at}
                  onRegenerate={handleRegenerateHistorical}
                  isRegenerating={isRegeneratingHistorical}
                />
              )}
            </div>
          </CardHeader>
          <CardContent className="pt-6">
            {/* Show Progress when generating */}
            {isGeneratingHistorical ? (
              <div className="animate-slide-up p-6 bg-gradient-to-r from-indigo-50 to-purple-50 rounded-lg">
                <div className="flex items-center gap-3 mb-4">
                  <Loader2 className="w-6 h-6 text-indigo-600 animate-spin" />
                  <div className="flex-1">
                    <h4 className="font-semibold text-gray-900">Generating Historical Analysis</h4>
                    <p className="text-sm text-gray-600">{historicalMessage}</p>
                  </div>
                  <span className="text-lg font-bold text-indigo-600">{historicalProgress}%</span>
                </div>
                <div className="h-3 bg-gray-200 rounded-full overflow-hidden">
                  <div 
                    className="h-full bg-gradient-to-r from-indigo-500 to-purple-500 transition-all duration-500"
                    style={{ width: `${historicalProgress}%` }}
                  />
                </div>
              </div>
            ) : userSummary?.historical_analysis ? (
              <>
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
                    {userSummary.historical_analysis}
                  </ReactMarkdown>
                </div>
              </>
            ) : (
              <div className="text-center py-8">
                <p className="text-gray-600 mb-4">Historical analysis not yet generated.</p>
                <Button
                  onClick={handleGenerateHistorical}
                  disabled={isGeneratingHistorical}
                  className="min-w-[220px]"
                >
                  <TrendingUp className="mr-2 h-4 w-4" />
                  Generate Historical Analysis
                </Button>
              </div>
            )}
            
            {userSummary?.historical_analysis && (
              <div className="mt-6 flex gap-3">
                <Button
                  onClick={() => handleCopy(userSummary.historical_analysis, 'Historical Analysis')}
                  variant="outline"
                  className="flex items-center gap-2"
                >
                  <TrendingUp className="w-4 h-4" />
                  Copy Analysis
                </Button>
                <Button
                  onClick={() => handleCopy(
                    `LATEST HEALTH SUMMARY\n==================\n\n${userSummary.summary}\n\n\nHISTORICAL ANALYSIS\n==================\n\n${userSummary.historical_analysis}`,
                    'Complete Report'
                  )}
                  className="flex items-center gap-2"
                >
                  <FileText className="w-4 h-4" />
                  Copy Complete Report
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Historical Chat Interface */}
      {userSummary && (userSummary.summary || userSummary.historical_analysis) && (
        <HistoricalChatInterface 
          userId={userSummary.user_id}
          context={userSummary.summary}
          historicalAnalysis={userSummary.historical_analysis}
        />
      )}
    </div>
  )
}
