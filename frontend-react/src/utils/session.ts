/**
 * Session management utilities
 * Handles session ID generation and persistence using sessionStorage
 */

import { v4 as uuidv4 } from 'uuid';

const SESSION_ID_KEY = 'chat_session_id';

/**
 * Get or create a session ID
 * - Uses sessionStorage (persists only for the current tab)
 * - Auto-generates a new UUID if one doesn't exist
 */
export function getSessionId(): string {
    let sessionId = sessionStorage.getItem(SESSION_ID_KEY);

    if (!sessionId) {
        sessionId = uuidv4();
        sessionStorage.setItem(SESSION_ID_KEY, sessionId);
    }

    return sessionId;
}

/**
 * Clear the current session ID
 * Useful for manually resetting the session
 */
export function clearSessionId(): void {
    sessionStorage.removeItem(SESSION_ID_KEY);
}

/**
 * Get a new session ID by clearing the old one and generating a new one
 */
export function refreshSessionId(): string {
    clearSessionId();
    return getSessionId();
}
