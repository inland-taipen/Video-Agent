// src/agents/llm.ts — shared LLM caller, proxied through the backend
// The Gemini API key lives ONLY in backend/.env; the browser never sees it.

export async function callLLM(
  _apiKey: string, // kept for signature compatibility; backend reads key from env
  prompt: string,
  jsonMode = true,
  model = 'gemini-3.1-flash-lite',
): Promise<string> {
  const backendUrl = import.meta.env.VITE_BACKEND_URL || '';
  const res = await fetch(`${backendUrl}/api/llm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt, json_mode: jsonMode, model }),
  });

  if (!res.ok) throw new Error(await friendlyError(res));

  const data = await res.json();
  const text: string = data?.text ?? '';
  if (!text) throw new Error('The AI returned an empty answer — please try again.');
  return text;
}

/** Turn a failed /api/llm response into a message a visitor can act on. */
async function friendlyError(res: Response): Promise<string> {
  const raw = await res.text().catch(() => '');
  let detail = raw;
  try {
    const d = JSON.parse(raw)?.detail;
    detail = typeof d === 'string' ? d : JSON.stringify(d ?? raw);
  } catch { /* not JSON */ }

  if (res.status === 429) return 'Too many requests right now — please wait a minute and try again.';
  // "All LLM providers failed: A not set | B not set | C not set" → nothing is configured.
  const parts = detail.replace(/^All LLM providers failed:\s*/, '').split('|').map((x) => x.trim());
  if (parts.length && parts.every((x) => /not set$/.test(x))) {
    return "The AI service isn't set up on this server yet (no API key configured). Please contact the site owner.";
  }
  if (/\b429\b|quota|rate.?limit/i.test(detail)) {
    return 'The AI service is busy or out of free quota — please try again in a minute.';
  }
  if (/\b(401|403)\b|invalid.*key|api key not valid/i.test(detail)) {
    return "The server's AI key was rejected. Please contact the site owner.";
  }
  if (res.status >= 500) return `The AI service failed to respond (${res.status}). Please try again.`;
  return `AI request failed (${res.status}): ${detail.slice(0, 200)}`;
}
