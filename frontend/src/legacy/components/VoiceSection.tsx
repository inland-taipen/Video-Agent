// src/legacy/components/VoiceSection.tsx — recreate the person's voice (voice cloning) from a recording.
import React, { useEffect, useRef, useState } from 'react';
import { AudioLines, Pause, Play, Trash2, Upload } from 'lucide-react';
import { api, fetchSpeech, fmtTime, Persona, VoiceStatus } from '../api';
import { ErrorNote, Spinner, StatusPill } from './common';

function parseTime(v: string): number {
  const parts = v.trim().split(':').map((x) => Number(x));
  if (parts.some((n) => Number.isNaN(n))) return 0;
  return parts.reduce((acc, n) => acc * 60 + n, 0);
}

export function VoiceSection({ persona, onChanged }: { persona: Persona; onChanged: () => void }) {
  const first = persona.name.split(' ')[0];
  const isOwner = persona.role === 'owner';
  const [status, setStatus] = useState<VoiceStatus | null>(null);
  const [error, setError] = useState('');
  const [showSetup, setShowSetup] = useState(false);

  const load = () => { api.voiceStatus(persona.id).then(setStatus).catch((e) => setError(e.message)); };
  useEffect(load, [persona.id, persona.voice?.created_at]);

  if (!status) return <section className="lg-card"><h3><AudioLines size={18} /> Voice</h3>{error ? <ErrorNote message={error} onRetry={load} /> : <Spinner label="Loading…" />}</section>;

  const current = status.current;
  return (
    <section className="lg-card">
      <h3><AudioLines size={18} /> Voice</h3>
      {current ? (
        <>
          <p>
            Calls use <strong>{first}’s recreated voice</strong>{' '}
            {current.available ? <StatusPill status="working" /> : <StatusPill status="unavailable" />}
          </p>
          <p className="lg-small lg-muted">
            Made from {current.source?.kind === 'upload' ? `the uploaded clip “${current.source.title}”` : `the recording “${current.source?.title}”`}
            {current.sample_seconds ? ` (${Math.round(current.sample_seconds)} seconds of speech)` : ''}
            {current.created_by ? ` by ${current.created_by}` : ''}
            {current.created_at ? ` on ${new Date(current.created_at).toLocaleDateString()}` : ''}.
            It is an AI-generated voice and is always labelled that way. If the voice service is unavailable, calls fall back to a computer voice.
          </p>
          {!current.available && <p className="lg-small lg-warn-text">The voice service isn’t configured on this server right now, so calls use the computer voice.</p>}
          <div className="lg-actions">
            <PreviewButton persona={persona} />
            {isOwner && !showSetup && <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={() => setShowSetup(true)}>Replace with a better sample</button>}
            {isOwner && <RemoveButton persona={persona} onRemoved={() => { onChanged(); load(); }} />}
          </div>
        </>
      ) : (
        <>
          <p>Current voice: <strong>computer voice</strong> — not {first}’s own.</p>
          {!isOwner && <p className="lg-small lg-muted">Only the owner of this legacy can recreate {first}’s voice.</p>}
        </>
      )}

      {isOwner && (!current || showSetup) && (
        status.can_clone ? (
          <CloneForm persona={persona} status={status} onCancel={current ? () => setShowSetup(false) : undefined}
            onDone={() => { setShowSetup(false); onChanged(); load(); }} />
        ) : (
          <p className="lg-small lg-muted">
            Recreating {first}’s real voice isn’t set up on this server yet. The administrator can enable it for free by adding a
            Fish Audio API key (<code>FISH_AUDIO_API_KEY</code>) or an Inworld API key (<code>INWORLD_API_KEY</code>).
          </p>
        )
      )}
    </section>
  );
}

function CloneForm({ persona, status, onDone, onCancel }: { persona: Persona; status: VoiceStatus; onDone: () => void; onCancel?: () => void }) {
  const first = persona.name.split(' ')[0];
  const [mode, setMode] = useState<'recording' | 'upload'>(status.candidates.length ? 'recording' : 'upload');
  const [recordingId, setRecordingId] = useState(status.candidates[0]?.id || '');
  const [start, setStart] = useState('0:00');
  const [seconds, setSeconds] = useState(30);
  const [file, setFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const chosen = status.candidates.find((c) => c.id === recordingId);
  const ready = consent && (mode === 'upload' ? !!file : !!recordingId);

  const submit = async () => {
    setBusy(true); setError('');
    const f = new FormData();
    f.append('consent_accepted', 'true');
    f.append('seconds', String(seconds));
    if (mode === 'upload' && file) f.append('file', file);
    else { f.append('recording_id', recordingId); f.append('start', String(parseTime(start))); }
    try {
      await api.cloneVoice(persona.id, f);
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="lg-stack lg-voice-form">
      <h4>Recreate {first}’s voice</h4>
      <p className="lg-small lg-muted">
        Pick 15–60 seconds where <strong>only {first} is speaking</strong>, clearly and without music or background noise.
        Clean audio matters more than length. We cut that part out, clean it up, and create an AI voice from it
        with {status.clone_provider_label}. {status.clone_provider_note}
      </p>

      <div className="lg-actions" role="radiogroup" aria-label="Voice sample source">
        <button className={`lg-btn lg-btn--sm ${mode === 'recording' ? 'lg-btn--primary' : 'lg-btn--ghost'}`} role="radio"
          aria-checked={mode === 'recording'} disabled={!status.candidates.length} onClick={() => setMode('recording')}>From a recording</button>
        <button className={`lg-btn lg-btn--sm ${mode === 'upload' ? 'lg-btn--primary' : 'lg-btn--ghost'}`} role="radio"
          aria-checked={mode === 'upload'} onClick={() => setMode('upload')}><Upload size={14} /> Upload a clip</button>
      </div>

      {mode === 'recording' ? (
        <>
          <label className="lg-field"><span>Recording</span>
            <select value={recordingId} onChange={(e) => setRecordingId(e.target.value)}>
              {status.candidates.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title}{c.duration_sec ? ` — ${fmtTime(c.duration_sec)}` : ''}{c.speaker_mode === 'solo' ? ' (only them speaking)' : c.speaker_mode === 'interview' ? ' (interview — pick a part where they talk)' : ''}
                </option>
              ))}
            </select>
          </label>
          <div className="lg-row">
            <label className="lg-field"><span>Start at (min:sec)</span>
              <input value={start} onChange={(e) => setStart(e.target.value)} placeholder="0:00" inputMode="numeric" />
            </label>
            <label className="lg-field"><span>Length: {seconds} seconds</span>
              <input type="range" min={15} max={60} step={5} value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} />
            </label>
          </div>
          {chosen?.duration_sec != null && parseTime(start) > chosen.duration_sec && (
            <p className="lg-small lg-warn-text">That start time is after the end of the recording ({fmtTime(chosen.duration_sec)}).</p>
          )}
        </>
      ) : (
        <label className="lg-field"><span>Audio clip of {first} speaking (MP3, WAV, M4A…)</span>
          <input type="file" accept="audio/*,video/mp4,video/webm" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        </label>
      )}

      <label className="lg-check">
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
        <span>{status.consent_text}</span>
      </label>

      <ErrorNote message={error} />
      <div className="lg-actions">
        <button className="lg-btn lg-btn--primary" disabled={!ready || busy} onClick={submit}>
          {busy ? <Spinner label="Creating the voice — this can take a minute…" /> : <>Recreate {first}’s voice</>}
        </button>
        {onCancel && !busy && <button className="lg-btn lg-btn--ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </div>
  );
}

function PreviewButton({ persona }: { persona: Persona }) {
  const first = persona.name.split(' ')[0];
  const [state, setState] = useState<'idle' | 'loading' | 'playing'>('idle');
  const [error, setError] = useState('');
  const audio = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => { audio.current?.pause(); }, []);

  const play = async () => {
    if (state === 'playing') { audio.current?.pause(); setState('idle'); return; }
    setState('loading'); setError('');
    try {
      const blob = await fetchSpeech(persona.id, `Hello, it's ${first}. This is an AI recreation of my voice, made from my recordings.`);
      const url = URL.createObjectURL(blob);
      const a = new Audio(url);
      audio.current = a;
      a.onended = () => { setState('idle'); URL.revokeObjectURL(url); };
      await a.play();
      setState('playing');
    } catch (e) {
      setError((e as Error).message); setState('idle');
    }
  };
  return (
    <>
      <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={play} disabled={state === 'loading'}>
        {state === 'loading' ? <Spinner label="Generating…" /> : state === 'playing' ? <><Pause size={14} /> Stop</> : <><Play size={14} /> Hear a sample</>}
      </button>
      {error && <ErrorNote message={error} />}
    </>
  );
}

function RemoveButton({ persona, onRemoved }: { persona: Persona; onRemoved: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const remove = async () => {
    setBusy(true); setError('');
    try { await api.removeVoice(persona.id); onRemoved(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); setConfirming(false); }
  };
  if (!confirming) return <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={() => setConfirming(true)}><Trash2 size={14} /> Remove voice</button>;
  return (
    <>
      <span className="lg-small">Delete the recreated voice and its sample?</span>
      <button className="lg-btn lg-btn--danger lg-btn--sm" disabled={busy} onClick={remove}>{busy ? 'Removing…' : 'Yes, remove'}</button>
      <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={() => setConfirming(false)}>Keep</button>
      {error && <ErrorNote message={error} />}
    </>
  );
}
