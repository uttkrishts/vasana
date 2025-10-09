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
}
