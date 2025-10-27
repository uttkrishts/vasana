const API_BASE = '/api/v1'

export interface SummaryResponse {
  ticket_number: number
  summary: string
  status: string
}

export interface ValidationResponse {
  ticket_number: number
  is_valid: boolean
  message: string
}

export interface ChatResponse {
  ticket_number: number
  response: string
  status: string
}

export const api = {
  async validateTicket(ticketNumber: number): Promise<ValidationResponse> {
    const response = await fetch(`${API_BASE}/tickets/${ticketNumber}/validate`)
    if (!response.ok) {
      throw new Error('Failed to validate ticket')
    }
    return response.json()
  },

  async generateSummary(ticketNumber: number): Promise<SummaryResponse> {
    const response = await fetch(`${API_BASE}/summary/generate`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ ticket_number: ticketNumber }),
    })
    
    if (!response.ok) {
      const error = await response.json()
      throw new Error(error.detail || 'Failed to generate summary')
    }
    
    return response.json()
  },

  async chat(
    ticketNumber: number, 
    message: string, 
    context: string,
    conversationHistory: Array<{role: string; content: string}> = []
  ): Promise<ChatResponse> {
    const response = await fetch(`${API_BASE}/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        ticket_number: ticketNumber,
        message,
        context,
        conversation_history: conversationHistory,
      }),
    })
    
    if (!response.ok) {
      throw new Error('Failed to send message')
    }
    
    return response.json()
  },
// TODO Remove this api from BE as well as FE
  async downloadLabReport(ticketNumber: number): Promise<void> {
    const response = await fetch(`${API_BASE}/tickets/${ticketNumber}/lab-report`)
    
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to download lab report' }))
      throw new Error(error.detail || 'Failed to download lab report')
    }
    
    // Get filename from Content-Disposition header or use default
    const contentDisposition = response.headers.get('Content-Disposition')
    let filename = `lab_report_${ticketNumber}.pdf`
    
    if (contentDisposition) {
      const filenameMatch = contentDisposition.match(/filename="?(.+)"?/i)
      if (filenameMatch) {
        filename = filenameMatch[1]
      }
    }
    
    // Download the file
    const blob = await response.blob()
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    window.URL.revokeObjectURL(url)
  },
}
