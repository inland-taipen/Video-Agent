// src/legacy/components/ChatScreen.tsx — talk with the AI recreation by typing (no microphone needed).
// Same grounded conversation engine as the voice call; each answer can be heard and saved as a moment.
import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Bookmark, BookmarkCheck, Pause, Send, Volume2 } from 'lucide-react';
import { api, ApiError, fetchSpeech, Memory, Persona, streamReply } from '../api';
import { go } from '../nav';
import { speakOnce } from '../voice/browserTTS';
import { ErrorNote, Portrait, Spinner } from './common';

interface Msg { key: string; role: 'user' | 'persona'; text: string; turnId?: string; sources?: Memory[]; grounded?: boolean; pending?: boolean; saved?: boolean }

export function ChatScreen({ id }: { id: string }) {
  const [persona, setPersona] = useState<Persona | null>(null);
  const [cid, setCid] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const cidRef = useRef<string | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const p = await api.persona(id);
        if (!alive) return;
        setPersona(p);
        const conv = await api.startConversation(id);
        if (!alive) { api.endConversation(conv.conversation_id).catch(() => undefined); return; }
        cidRef.current = conv.conversation_id;
        setCid(conv.conversation_id);
        setMsgs([{ key: 'greet', role: 'persona', text: conv.greeting }]);
      } catch (e) { if (alive) setError((e as Error).message); }
    })();
    return () => {
      alive = false;
      abort.current?.abort();
      if (cidRef.current) api.endConversation(cidRef.current).catch(() => undefined);
    };
  }, [id]);

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [msgs]);

  const send = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const text = draft.trim();
    if (!text || !cid || busy) return;
    setDraft(''); setError(''); setBusy(true);
    const key = String(Date.now());
    setMsgs((m) => [...m, { key: `u${key}`, role: 'user', text }, { key: `p${key}`, role: 'persona', text: '', pending: true }]);
    const patch = (fn: (m: Msg) => Msg) => setMsgs((all) => all.map((m) => (m.key === `p${key}` ? fn(m) : m)));
    abort.current = new AbortController();
    try {
      for await (const ev of streamReply(cid, text, abort.current.signal)) {
        if (ev.type === 'meta') patch((m) => ({ ...m, turnId: ev.turn_id, sources: ev.sources, grounded: ev.grounded }));
        else if (ev.type === 'delta') patch((m) => ({ ...m, text: m.text + ev.text }));
        else if (ev.type === 'done') patch((m) => ({ ...m, text: ev.text, pending: false }));
        else if (ev.type === 'error') { setError(ev.message); patch((m) => ({ ...m, pending: false })); }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Couldn’t get an answer. Please try again.');
      setMsgs((all) => all.filter((m) => !(m.key === `p${key}` && !m.text)));
    } finally {
      patch((m) => ({ ...m, pending: false }));
      setBusy(false);
    }
  };

  if (error && !persona) return <div className="lg-page"><ErrorNote message={error} /><button className="lg-btn lg-btn--ghost" onClick={() => go('')}>Back</button></div>;
  if (!persona) return <div className="lg-page"><Spinner label="Loading…" /></div>;
  const first = persona.name.split(' ')[0];

  return (
    <div className="lg-page lg-chat">
      <header className="lg-chat__head">
        <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={() => go(`/p/${id}`)}><ArrowLeft size={14} /> Back</button>
        <Portrait persona={persona} size={44} />
        <div>
          <strong>{persona.name}</strong>
          <div className="lg-small lg-muted">AI recreation — not the real {first}. Answers come only from recorded memories.</div>
        </div>
      </header>

      <div className="lg-chat__log" aria-live="polite">
        {msgs.map((m) => (
          <div key={m.key} className={`lg-bubble lg-bubble--${m.role}`}>
            {m.pending && !m.text ? <Spinner label={`${first} is thinking…`} /> : <p>{m.text}</p>}
            {m.role === 'persona' && !m.pending && m.text && (
              <div className="lg-bubble__tools">
                <ListenButton persona={persona} text={m.text} />
                {m.turnId && <SaveButton turnId={m.turnId} saved={!!m.saved} onSaved={() => setMsgs((all) => all.map((x) => (x.key === m.key ? { ...x, saved: true } : x)))} />}
                {m.grounded === false && <span className="lg-small lg-muted">No matching recorded memory</span>}
              </div>
            )}
            {!!m.sources?.length && !m.pending && (
              <div className="lg-bubble__sources">
                From: {m.sources.map((s) => <span key={s.id} className="lg-pill lg-pill--muted">{s.title}</span>)}
              </div>
            )}
          </div>
        ))}
        <div ref={bottom} />
      </div>

      <ErrorNote message={error} />
      <form className="lg-chat__input" onSubmit={send}>
        <textarea className="lg-input" rows={2} value={draft} disabled={!cid} placeholder={`Ask ${first} something…`} aria-label="Your message"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(); } }} />
        <button className="lg-btn lg-btn--primary" disabled={!draft.trim() || busy || !cid} aria-label="Send"><Send size={16} /></button>
      </form>
    </div>
  );
}

export function ListenButton({ persona, text }: { persona: Persona; text: string }) {
  const [state, setState] = useState<'idle' | 'loading' | 'playing'>('idle');
  const audio = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => { audio.current?.pause(); if (typeof speechSynthesis !== 'undefined') speechSynthesis.cancel(); }, []);

  const stop = () => {
    audio.current?.pause();
    if (typeof speechSynthesis !== 'undefined') speechSynthesis.cancel();
    setState('idle');
  };
  const play = async () => {
    if (state !== 'idle') { stop(); return; }
    if (persona.voice_provider && persona.voice_provider !== 'browser') {
      setState('loading');
      try {
        const url = URL.createObjectURL(await fetchSpeech(persona.id, text.slice(0, 1500)));
        const a = new Audio(url);
        audio.current = a;
        a.onended = () => { setState('idle'); URL.revokeObjectURL(url); };
        await a.play();
        setState('playing');
        return;
      } catch { /* fall back to the computer voice */ }
    }
    setState('playing');
    await speakOnce(text, persona.language);
    setState('idle');
  };
  const recreated = persona.voice_provider !== 'browser';
  return (
    <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={play} title={recreated ? 'Play in their AI-recreated voice' : 'Play with a computer voice'}>
      {state === 'loading' ? <Spinner /> : state === 'playing' ? <><Pause size={14} /> Stop</> : <><Volume2 size={14} /> Listen</>}
    </button>
  );
}

export function SaveButton({ turnId, saved, onSaved }: { turnId: string; saved: boolean; onSaved: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  if (saved) return <span className="lg-small lg-saved"><BookmarkCheck size={14} /> Saved to Moments</span>;
  return (
    <>
      <button className="lg-btn lg-btn--ghost lg-btn--sm" disabled={busy} title="Save this answer for the whole family"
        onClick={async () => { setBusy(true); setErr(''); try { await api.saveMoment(turnId); onSaved(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } }}>
        <Bookmark size={14} /> Save moment
      </button>
      {err && <span className="lg-small lg-warn-text">{err}</span>}
    </>
  );
}
