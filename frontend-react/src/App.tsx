import { useState } from 'react'
import { ActivitySquare, FileText, Users } from 'lucide-react'
import TicketInput from './components/TicketInput'
import SummaryDisplay from './components/SummaryDisplay'
import ChatInterface from './components/ChatInterface'
import UserHealthSummary from './components/UserHealthSummary'

type ViewMode = 'ticket' | 'user'

function App() {
  const [viewMode, setViewMode] = useState<ViewMode>('user')
  const [ticketNumber, setTicketNumber] = useState<number | null>(null)
  const [summary, setSummary] = useState<string>('')
  const [isLoading, setIsLoading] = useState(false)

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 via-white to-indigo-50">
      <div className="container mx-auto px-4 py-8 max-w-7xl">
        {/* Header */}
        <header className="text-center mb-8">
          <div className="flex items-center justify-center gap-3 mb-4">
            <ActivitySquare className="w-12 h-12 text-blue-600" />
            <h1 className="text-4xl font-bold bg-gradient-to-r from-blue-600 to-indigo-600 bg-clip-text text-transparent">
              Health Summary System
            </h1>
          </div>
          <p className="text-gray-600 text-lg">
            Generate comprehensive health assessments with historical insights
          </p>
        </header>

        {/* Mode Selector */}
        <div className="flex justify-center mb-8">
          <div className="inline-flex rounded-lg border border-gray-300 bg-white shadow-sm">
            <button
              onClick={() => setViewMode('user')}
              className={`flex items-center gap-2 px-6 py-3 rounded-l-lg font-medium transition-colors ${
                viewMode === 'user'
                  ? 'bg-blue-600 text-white'
                  : 'bg-white text-gray-700 hover:bg-gray-50'
              }`}
            >
              <Users className="w-5 h-5" />
              Member-Based Summary
            </button>
            <button
              onClick={() => setViewMode('ticket')}
              className={`flex items-center gap-2 px-6 py-3 rounded-r-lg font-medium transition-colors ${
                viewMode === 'ticket'
                  ? 'bg-blue-600 text-white'
                  : 'bg-white text-gray-700 hover:bg-gray-50'
              }`}
            >
              <FileText className="w-5 h-5" />
              Ticket-Based Summary
            </button>
          </div>
        </div>

        {/* Main Content */}
        <div className="space-y-6">
          {viewMode === 'user' ? (
            <UserHealthSummary />
          ) : (
            <>
              <TicketInput 
                onSummaryGenerated={(ticket, summaryText) => {
                  setTicketNumber(ticket)
                  setSummary(summaryText)
                }}
                isLoading={isLoading}
                setIsLoading={setIsLoading}
              />

              {summary && (
                <>
                  <SummaryDisplay summary={summary} ticketNumber={ticketNumber!} />
                  <ChatInterface 
                    ticketNumber={ticketNumber!} 
                    context={summary} 
                  />
                </>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        <footer className="mt-16 text-center text-gray-500 text-sm">
          <p>&copy; 2025 Vasana Health Summary System</p>
        </footer>
      </div>
    </div>
  )
}

export default App
