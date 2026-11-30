// This is a server address, never a private API key.
const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

export async function post(path, body) {
  // 1. Send JSON to FastAPI. The timeout also releases the loading state.
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body), signal: AbortSignal.timeout(180000),
    });
  } catch {
    throw new Error('Could not reach the backend or the request timed out. Check the backend terminal and refund ledger before retrying a refund.');
  }
  // 2. Return the reply or show the readable API error.
  const result = await response.json();
  if (!response.ok) {
    throw new Error(typeof result.detail === 'string' ? result.detail : 'The request was not accepted. Check your message and try again.');
  }
  return result;
}
