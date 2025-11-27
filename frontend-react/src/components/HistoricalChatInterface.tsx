import { useState, useRef, useEffect } from 'react'
import { MessageCircle, Send, Loader2 } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkBreaks from 'remark-breaks'
import { Button } from './ui/Button'
import { Input } from './ui/Input'
import { Card, CardContent, CardHeader, CardTitle } from './ui/Card'
import { api } from '../api/client'
import { refreshSessionId } from '../utils/session'

interface Message {
  role: 'user' | 'assistant'
  content: string
}

interface HistoricalChatInterfaceProps {
  userId: string
  context: string
  historicalAnalysis?: string
}

export default function HistoricalChatInterface({ userId, context, historicalAnalysis }: HistoricalChatInterfaceProps) {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }

  useEffect(() => {
    scrollToBottom()
  }, [messages])

  const handleSend = async () => {
    if (!input.trim()) return

    const userMessage: Message = { role: 'user', content: input }
    const currentInput = input
    setMessages(prev => [...prev, userMessage])
    setInput('')
    setIsLoading(true)
    setError(null)

    try {
      // Combine context with historical analysis for better chat context
      const fullContext = historicalAnalysis
        ? `${context}\n\nHistorical Analysis:\n${historicalAnalysis}`
        : context

      // Send conversation history to maintain context
      const response = await api.chatWithUser(userId, currentInput, fullContext, messages)
      const assistantMessage: Message = { role: 'assistant', content: response.response }
      setMessages(prev => [...prev, assistantMessage])
    } catch (error) {
      console.error('Chat error:', error)
      setError(error instanceof Error ? error.message : 'Failed to send message')
      const errorMessage: Message = {
        role: 'assistant',
        content: 'Sorry, I encountered an error processing your message. Please try again.'
      }
      setMessages(prev => [...prev, errorMessage])
    } finally {
      setIsLoading(false)
    }
  }

  const handleClearChat = () => {
    setMessages([])
    refreshSessionId() // Generate a new session_id for a fresh chat
  }

  return (
    <Card className="shadow-lg">
      <CardHeader>
        <CardTitle className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <MessageCircle className="w-6 h-6 text-blue-600" />
            Ask Questions About Health Analysis
          </div>
          {messages.length > 0 && (
            <button
              onClick={handleClearChat}
              className="text-sm text-gray-500 hover:text-gray-700 transition-colors"
            >
              Clear Chat
            </button>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent>
        <div className="space-y-4">
          {/* Messages */}
          <div className="bg-gray-50 rounded-lg p-4 min-h-[200px] max-h-[400px] overflow-y-auto space-y-3">
            {messages.length === 0 ? (
              <div className="text-center py-8">
                <p className="text-gray-500 mb-3">
                  Ask questions about the health summary and historical trends...
                </p>
                <div className="text-xs text-gray-400 space-y-1">
                  <p>💡 Example questions:</p>
                  <p>• "What trends do you see in my health data?"</p>
                  <p>• "How have my vitals changed over time?"</p>
                  <p>• "What should I focus on for improvement?"</p>
                  <p>• "Explain the historical analysis findings"</p>
                </div>
              </div>
            ) : (
              messages.map((message, index) => (
                <div
                  key={index}
                  className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[80%] rounded-lg px-4 py-2 ${message.role === 'user'
                      ? 'bg-blue-600 text-white'
                      : 'bg-white border border-gray-200 text-gray-800'
                      }`}
                  >
                    {message.role === 'user' ? (
                      <p className="text-sm whitespace-pre-wrap">{message.content}</p>
                    ) : (
                      <div className="text-sm">
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm, remarkBreaks]}
                          className="text-gray-800"
                          components={{
                            h1: ({ node, ...props }) => <h1 className="text-xl font-bold mt-4 mb-3 text-gray-900" {...props} />,
                            h2: ({ node, ...props }) => <h2 className="text-lg font-semibold mt-3 mb-2 text-gray-900" {...props} />,
                            h3: ({ node, ...props }) => <h3 className="text-base font-semibold mt-2 mb-2 text-gray-800" {...props} />,
                            p: ({ node, ...props }) => <p className="mb-2 leading-relaxed whitespace-pre-wrap" {...props} />,
                            ul: ({ node, ...props }) => <ul className="list-disc list-outside ml-6 mb-2 space-y-1" {...props} />,
                            ol: ({ node, ...props }) => <ol className="list-decimal list-outside ml-6 mb-2 space-y-1" {...props} />,
                            li: ({ node, ...props }) => <li className="ml-0 leading-relaxed" {...props} />,
                            strong: ({ node, ...props }) => <strong className="font-semibold text-gray-900" {...props} />,
                            em: ({ node, ...props }) => <em className="italic" {...props} />,
                            code: ({ node, inline, ...props }: any) =>
                              inline ? (
                                <code className="bg-gray-200 px-1.5 py-0.5 rounded text-sm font-mono" {...props} />
                              ) : (
                                <code className="block bg-gray-200 p-3 rounded text-sm font-mono overflow-x-auto" {...props} />
                              ),
                            blockquote: ({ node, ...props }) => <blockquote className="border-l-4 border-blue-500 pl-4 italic my-2" {...props} />,
                            table: ({ node, ...props }) => <table className="min-w-full border-collapse border border-gray-300 my-2" {...props} />,
                            th: ({ node, ...props }) => <th className="border border-gray-300 px-3 py-2 bg-gray-100 font-semibold" {...props} />,
                            td: ({ node, ...props }) => <td className="border border-gray-300 px-3 py-2" {...props} />,
                          }}
                        >
                          {message.content}
                        </ReactMarkdown>
                      </div>
                    )}
                  </div>
                </div>
              ))
            )}
            {isLoading && (
              <div className="flex justify-start">
                <div className="bg-white border border-gray-200 rounded-lg px-4 py-2">
                  <Loader2 className="w-4 h-4 animate-spin text-gray-600" />
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Error Message */}
          {error && (
            <div className="bg-red-50 border border-red-200 rounded-lg p-3 text-sm text-red-700">
              {error}
            </div>
          )}

          {/* Input */}
          <div className="flex gap-2">
            <Input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyPress={(e) => e.key === 'Enter' && !isLoading && handleSend()}
              placeholder="Ask a question about your health analysis..."
              disabled={isLoading}
              className="flex-1"
            />
            <Button
              onClick={handleSend}
              disabled={!input.trim() || isLoading}
              className="gap-2"
            >
              {isLoading ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Send className="w-4 h-4" />
              )}
              Send
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  )
}
