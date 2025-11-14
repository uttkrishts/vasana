const API_BASE = '/api/v1'

// Default timeout: 1 hour (3600000 ms)
const DEFAULT_TIMEOUT = 3600000

/**
 * Fetch with timeout support
 * @param url - URL to fetch
 * @param options - Fetch options
 * @param timeout - Timeout in milliseconds (default: 1 hour)
 */
async function fetchWithTimeout(
  url: string, 
  options: RequestInit = {}, 
  timeout: number = DEFAULT_TIMEOUT
): Promise<Response> {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeout)
  
  try {
    const response = await fetch(url, {
      ...options,
      signal: controller.signal,
    })
    clearTimeout(timeoutId)
    return response
  } catch (error: any) {
    clearTimeout(timeoutId)
    if (error.name === 'AbortError') {
      throw new Error(`Request timeout after ${timeout / 1000} seconds`)
    }
    throw error
  }
}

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

export interface UserValidationResponse {
  user_id: string
  is_valid: boolean
  ticket_count: number
  message: string
}

export interface UserTicket {
  ticket_number: number
  ticket_date: string
}

export interface UserTicketsResponse {
  user_id: string
  total_tickets: number
  tickets: UserTicket[]
  status: string
}

export interface AssessmentAnalysis {
  assessment_type: string
  assessment_name: string
  analysis: string
  ticket_count: number
}

export interface UserSummaryResponse {
  user_id: string
  latest_ticket: number
  total_tickets: number
  summary: string
  historical_analysis: string
  assessment_analyses: AssessmentAnalysis[]
  status: string
  cached?: boolean
  processing_time?: number
  generated_at?: string
}

export interface JobResponse {
  job_id: string
  status: string
  message: string
}

export interface JobStatusResponse {
  job_id: string
  status: string
  message: string
  progress: number
  created_at?: string
  started_at?: string
  ended_at?: string
  result?: any
  error?: string
}

export interface UserChatResponse {
  user_id: string
  response: string
  status: string
}

export const api = {
  async validateTicket(ticketNumber: number): Promise<ValidationResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/tickets/${ticketNumber}/validate`)
    if (!response.ok) {
      throw new Error('Failed to validate ticket')
    }
    return response.json()
  },

  // NOTE: This is the OLD blocking endpoint - kept for backwards compatibility
  // For the immersive experience, use SummaryProgressTracker component directly
  // which connects to: GET /api/v1/tickets/{ticketNumber}/stream
  async generateSummary(ticketNumber: number): Promise<SummaryResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/summary/generate`, {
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

  // Get the streaming URL for immersive progress tracking
  getStreamingUrl(ticketNumber: number): string {
    return `${API_BASE}/tickets/${ticketNumber}/stream`
  },

  async chat(
    ticketNumber: number, 
    message: string, 
    context: string,
    conversationHistory: Array<{role: string; content: string}> = []
  ): Promise<ChatResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/chat`, {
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

  async chatWithUser(
    userId: string, 
    message: string, 
    context: string,
    conversationHistory: Array<{role: string; content: string}> = []
  ): Promise<UserChatResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/users/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        user_id: userId,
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
    const response = await fetchWithTimeout(`${API_BASE}/tickets/${ticketNumber}/lab-report`)
    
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

  // User-based endpoints
  async validateUser(userId: string): Promise<UserValidationResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/users/${userId}/validate`)
    if (!response.ok) {
      throw new Error('Failed to validate member')
    }
    return response.json()
  },

  async getUserTickets(userId: string): Promise<UserTicketsResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/users/${userId}/tickets`)
    if (!response.ok) {
      const error = await response.json()
      throw new Error(error.detail || 'Failed to fetch member tickets')
    }
    return response.json()
  },

  async generateUserSummary(userId: string, forceRegenerate: boolean = false): Promise<UserSummaryResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/users/summary/generate`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ 
        user_id: userId,
        force_regenerate: forceRegenerate
      }),
    })
    
    if (!response.ok) {
      const error = await response.json()
      throw new Error(error.detail || 'Failed to generate member summary')
    }
    
    return response.json()
  },

  // NOTE: This is the OLD blocking endpoint - kept for backwards compatibility
  // For the immersive experience, use EventSource to connect to:
  // GET /api/v1/users/{userId}/historical/stream
  async generateHistoricalAnalysis(userId: string, forceRegenerate: boolean = false): Promise<UserSummaryResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/users/summary/historical`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ 
        user_id: userId,
        force_regenerate: forceRegenerate
      }),
    })
    
    if (!response.ok) {
      const error = await response.json()
      throw new Error(error.detail || 'Failed to generate historical analysis')
    }
    
    return response.json()
  },

  // Get the streaming URL for historical analysis progress tracking
  getHistoricalAnalysisStreamUrl(userId: string): string {
    return `${API_BASE}/users/${userId}/historical/stream`
  },

  // ============================================================================
  // JOB-BASED ASYNC ENDPOINTS (Redis Queue with Polling)
  // ============================================================================

  async submitSummaryJob(ticketNumber: number): Promise<JobResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/summary/generate-async`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ ticket_number: ticketNumber }),
    })
    
    if (!response.ok) {
      const error = await response.json()
      throw new Error(error.detail || 'Failed to submit summary job')
    }
    
    return response.json()
  },

  async submitHistoricalJob(userId: string): Promise<JobResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/users/historical/generate-async`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ user_id: userId }),
    })
    
    if (!response.ok) {
      const error = await response.json()
      throw new Error(error.detail || 'Failed to submit historical job')
    }
    
    return response.json()
  },

  async getJobStatus(jobId: string): Promise<JobStatusResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/jobs/${jobId}/status`)
    
    if (!response.ok) {
      const error = await response.json()
      throw new Error(error.detail || 'Failed to get job status')
    }
    
    return response.json()
  },
}

