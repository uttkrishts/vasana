import { useState } from 'react'
import { CheckCircle2, XCircle, Loader2, Search } from 'lucide-react'
import { Button } from './ui/Button'
import { Input } from './ui/Input'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './ui/Card'
import { api } from '../api/client'

interface TicketInputProps {
  onSummaryGenerated: (ticketNumber: number, summary: string) => void
  isLoading: boolean
  setIsLoading: (loading: boolean) => void
}

export default function TicketInput({ onSummaryGenerated, isLoading, setIsLoading }: TicketInputProps) {
  const [ticketNumber, setTicketNumber] = useState('')
  const [validationMessage, setValidationMessage] = useState<{ type: 'success' | 'error' | 'info', text: string } | null>(null)
  const [isValidating, setIsValidating] = useState(false)
  const [isValid, setIsValid] = useState(false)

  const handleValidate = async () => {
    if (!ticketNumber) {
      setValidationMessage({ type: 'error', text: 'Please enter a ticket number' })
      return
    }

    setIsValidating(true)
    setValidationMessage({ type: 'info', text: 'Validating ticket...' })

    try {
      const result = await api.validateTicket(parseInt(ticketNumber))
      
      if (result.is_valid) {
        setValidationMessage({ type: 'success', text: `✓ Ticket ${ticketNumber} is valid and has all required data` })
        setIsValid(true)
      } else {
        setValidationMessage({ type: 'error', text: `✗ ${result.message}. Please check the ticket number.` })
        setIsValid(false)
      }
    } catch (error) {
      setValidationMessage({ type: 'error', text: `Error validating ticket: ${error instanceof Error ? error.message : 'Unknown error'}` })
      setIsValid(false)
    } finally {
      setIsValidating(false)
    }
  }

  const handleGenerate = async () => {
    if (!ticketNumber) {
      setValidationMessage({ type: 'error', text: 'Please enter a ticket number' })
      return
    }

    setIsLoading(true)
    setValidationMessage({ type: 'info', text: 'Generating summary... This may take 1-2 minutes.' })

    try {
      const result = await api.generateSummary(parseInt(ticketNumber))
      onSummaryGenerated(result.ticket_number, result.summary)
      setValidationMessage({ type: 'success', text: '✓ Summary generated successfully!' })
    } catch (error) {
      setValidationMessage({ type: 'error', text: `Error: ${error instanceof Error ? error.message : 'Unknown error'}` })
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <Card className="shadow-lg">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Search className="w-6 h-6 text-blue-600" />
          Enter Ticket Number
        </CardTitle>
        <CardDescription>
          Enter a patient ticket number to generate a comprehensive health summary
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex gap-3">
          <Input
            type="number"
            placeholder="e.g., 17969"
            value={ticketNumber}
            onChange={(e) => {
              setTicketNumber(e.target.value)
              setIsValid(false)
              setValidationMessage(null)
            }}
            onKeyPress={(e) => e.key === 'Enter' && handleValidate()}
            min="1"
            className="flex-1"
            disabled={isLoading}
          />
          <Button 
            onClick={handleValidate} 
            variant="outline"
            disabled={isValidating || isLoading}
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
            disabled={!isValid || isLoading}
            className="min-w-[150px]"
          >
            {isLoading ? (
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
  )
}
