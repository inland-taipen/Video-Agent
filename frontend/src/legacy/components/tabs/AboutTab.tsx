// src/legacy/components/tabs/AboutTab.tsx — consent records, learned style, voice status, deletion.
import React, { useState } from 'react';
import { Download, ShieldCheck } from 'lucide-react';
import { api, Capabilities, downloadFile, Persona } from '../../api';
import { go } from '../../nav';
import { ErrorNote } from '../common';
import { VoiceSection } from '../VoiceSection';

export function AboutTab({ persona, caps, onChanged }: { persona: Persona; caps: Capabilities | null; onChanged: () => void }) {
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState('');
  const style = persona.style_profile;
  const hasStyle = !!(style.tone || style.phrases?.length || style.address_terms?.length);

  const del = async () => {
    try { await api.deletePersona(persona.id); go(''); } catch (e) { setError((e as Error).message); }
  };

  return (
    <div className="lg-stack">
      <section className="lg-card">
        <h3><ShieldCheck size={18} /> Consent records</h3>
        {persona.consents?.length ? (
          <ul className="lg-bullets">
            {persona.consents.map((c, i) => (
              <li key={i}>{c.kind === 'persona_creation' ? 'Creation of this AI recreation' : 'Voice recreation'} — confirmed by {c.given_by} ({c.relationship}) on {new Date(c.accepted_at).toLocaleDateString()}</li>
            ))}
          </ul>
        ) : <p className="lg-muted">No consent records.</p>}
      </section>

      <VoiceSection persona={persona} onChanged={onChanged} />

      <ExportSection persona={persona} />

      <section className="lg-card">
        <h3>How they speak</h3>
        <p className="lg-small lg-muted">Learned from their own recordings and used to shape the AI’s tone.</p>
        {hasStyle ? (
          <>
            {style.tone && <p><strong>Tone:</strong> {style.tone}</p>}
            {!!style.phrases?.length && <p><strong>Phrases they used:</strong> {style.phrases.map((p) => `“${p}”`).join(', ')}</p>}
            {!!style.address_terms?.length && <p><strong>How they addressed people:</strong> {style.address_terms.join(', ')}</p>}
          </>
        ) : <p className="lg-muted">Nothing learned yet. This fills in once recordings are processed by the AI.</p>}
      </section>

      {persona.role === 'owner' && (
        <section className="lg-card lg-danger">
          <h3>Delete this legacy</h3>
          <p className="lg-small">Permanently deletes every recording, memory, and conversation for {persona.name}. This cannot be undone.</p>
          <label className="lg-field"><span>Type <strong>{persona.name}</strong> to confirm</span>
            <input value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          </label>
          <ErrorNote message={error} />
          <button className="lg-btn lg-btn--danger" disabled={confirm !== persona.name} onClick={del}>Delete permanently</button>
        </section>
      )}
    </div>
  );
}

function ExportSection({ persona }: { persona: Persona }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async () => {
    setBusy(true); setError('');
    try { await downloadFile(`/personas/${persona.id}/export`, `${persona.name.replace(/[^\w ]+/g, '').trim() || 'legacy'}-legacy.zip`); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <section className="lg-card">
      <h3><Download size={18} /> Download everything</h3>
      <p className="lg-small lg-muted">
        One zip file with every original recording, the transcripts, all memories, the biography, photos and saved moments — plus your
        own conversations (other people’s stay private). Keep it somewhere safe; it’s yours whatever happens to this site.
      </p>
      <ErrorNote message={error} />
      <button className="lg-btn lg-btn--primary" disabled={busy} onClick={run}>{busy ? 'Preparing the zip — large recordings take a while…' : 'Download as zip'}</button>
    </section>
  );
}
