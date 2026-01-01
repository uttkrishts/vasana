const API_BASE = '/api/v1'

// Default timeout: 1 hour (3600000 ms)
const DEFAULT_TIMEOUT = 3600000

// Import session utilities
import { getSessionId } from '../utils/session'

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
    if (error && error.name === 'AbortError') {
      throw new Error(`Request timeout after ${timeout / 1000} seconds`)
    }
    throw error
  }
}
export interface UserChatResponse {
  user_id: string
  response: string
  status: string
}

export interface UserValidationResponse {
  user_id: string
  is_valid: boolean
  ticket_count: number
  message: string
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

/* =======================
   API
======================= */

export const api = {
  async validateUser(userId: string): Promise<UserValidationResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/users/${userId}/validate`)
    if (!response.ok) {
      throw new Error('Failed to validate member')
    }
    return response.json()
  },
  async chatWithUser(
    userId: string,
    message: string,
    context: string,
    conversationHistory: Array<{ role: string; content: string }> = []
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
        session_id: getSessionId(), // Auto-generated UUID stored in sessionStorage
      }),
    })

    if (!response.ok) {
      throw new Error('Failed to send message')
    }

    return response.json()
  },
  /**
   * Submit summary generation job (existing name in your backend)
   * Endpoint: POST /api/v1/users/summary/generate-async
   */
  async submitUserSummaryJob(
    userId: string,
    forceRegenerate = false,
    for_member = false
  ): Promise<JobResponse> {
    const res = await fetchWithTimeout(`${API_BASE}/users/summary/generate-async`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        user_id: userId,
        force_regenerate: forceRegenerate,
        for_member: for_member,
        session_id: getSessionId(),
      }),
    })

    if (!res.ok) {
      // attempt to read error body
      try {
        const err = await res.json()
        throw new Error(err.detail || 'Failed to submit summary job')
      } catch {
        throw new Error('Failed to submit summary job')
      }
    }

    return res.json()
  },

  /**
   * Backwards-compatible alias so callers using `api.submitSummaryJob(...)`
   * (as in your component) will work.
   */
  async submitSummaryJob(userId: string, forceRegenerate = false, for_member = false): Promise<JobResponse> {
    return this.submitUserSummaryJob(userId, forceRegenerate, for_member)
  },

  /**
   * Submit historical analysis job (used by frontend)
   * Endpoint: POST /api/v1/users/historical/generate-async
   * If your backend uses a different path for historical jobs, update this path.
   */
  async submitHistoricalJob(userId: string, forceRegenerate = false): Promise<JobResponse> {
    const res = await fetchWithTimeout(`${API_BASE}/users/historical/generate-async`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        user_id: userId,
        force_regenerate: forceRegenerate,
        session_id: getSessionId(),
      }),
    })

    if (!res.ok) {
      try {
        const err = await res.json()
        throw new Error(err.detail || 'Failed to submit historical job')
      } catch {
        throw new Error('Failed to submit historical job')
      }
    }

    return res.json()
  },

  /**
   * Fetch job status for polling
   * Endpoint: GET /api/v1/jobs/{jobId}/status
   */
  async getJobStatus(jobId: string): Promise<JobStatusResponse> {
    const response = await fetchWithTimeout(`${API_BASE}/jobs/${jobId}/status`)

    if (!response.ok) {
      const error = await response.json()
      throw new Error(error.detail || 'Failed to get job status')
    }

    return response.json()
  },
}

// Export session utilities for external use
export { getSessionId, clearSessionId, refreshSessionId } from '../utils/session'
