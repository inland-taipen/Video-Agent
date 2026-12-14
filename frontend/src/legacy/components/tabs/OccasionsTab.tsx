// src/legacy/components/tabs/OccasionsTab.tsx — special days: on the date, the family sees their own recorded words.
import React, { useEffect, useState } from 'react';
import { CalendarHeart, Trash2 } from 'lucide-react';
import { api, Memory, Occasion, Persona } from '../../api';
import { ErrorNote, Spinner } from '../common';

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

export function OccasionsTab({ persona }: { persona: Persona }) {
  const [items, setItems] = useState<Occasion[] | null>(null);
  const [error, setError] = useState('');
  const canEdit = persona.role !== 'listener';
  const first = persona.name.split(' ')[0];
  const load = () => api.occasions(persona.id).then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [persona.id]);

  return (
    <div className="lg-two">
      <div className="lg-stack">
        <p className="lg-muted">On each of these dates, the people it’s for see a message on their home page — {first}’s own recorded words, and a note from the family.</p>
        <ErrorNote message={error} onRetry={load} />
        {!items && !error && <Spinner />}
        {items?.length === 0 && <div className="lg-card lg-empty"><CalendarHeart size={28} /><p>No special days yet.</p></div>}
        {items?.map((o) => (
          <article key={o.id} className="lg-card lg-occasion">
            <div className="lg-occasion__date"><span>{o.day}</span>{MONTHS[o.month - 1].slice(0, 3)}</div>
            <div className="lg-occasion__body">
              <strong>{o.title}</strong>
              <div className="lg-small lg-muted">For {o.for_name || 'the whole family'}{o.created_by ? ` · added by ${o.created_by}` : ''}</div>
              {o.message && <p>{o.message}</p>}
              {o.memory && <blockquote className="lg-small">{o.memory.excerpt ? `“${o.memory.excerpt}”` : o.memory.summary}<footer>— from “{o.memory.title}”</footer></blockquote>}
            </div>
            {canEdit && <button className="lg-btn lg-btn--ghost lg-btn--sm" aria-label="Delete" onClick={async () => { await api.deleteOccasion(o.id).catch((e) => setError(e.message)); load(); }}><Trash2 size={14} /></button>}
          </article>
        ))}
      </div>
      {canEdit ? <AddOccasion persona={persona} onAdded={load} /> : <div className="lg-card"><p className="lg-small">Editors and owners can add special days.</p></div>}
    </div>
  );
}

function AddOccasion({ persona, onAdded }: { persona: Persona; onAdded: () => void }) {
  const first = persona.name.split(' ')[0];
  const [title, setTitle] = useState('');
  const [month, setMonth] = useState(1);
  const [day, setDay] = useState(1);
  const [forUser, setForUser] = useState('');
  const [memoryId, setMemoryId] = useState('');
  const [message, setMessage] = useState('');
  const [members, setMembers] = useState<{ id: string; name: string; relationship: string }[]>([]);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    api.memberIds(persona.id).then(setMembers).catch(() => setMembers([]));
    api.memories(persona.id).then((m) => setMemories(m.filter((x) => x.source_kind === 'own_words'))).catch(() => setMemories([]));
  }, [persona.id]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError('');
    try {
      await api.addOccasion(persona.id, { title, month, day, for_user_id: forUser || null, memory_id: memoryId || null, message });
      setTitle(''); setMessage(''); setMemoryId(''); setForUser('');
      onAdded();
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  };
  const chosen = memories.find((m) => m.id === memoryId);

  return (
    <form className="lg-card lg-form" onSubmit={submit}>
      <h3><CalendarHeart size={18} /> Add a special day</h3>
      <label className="lg-field"><span>What day is it?</span><input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Rahul's birthday, Dadaji's birthday" /></label>
      <div className="lg-row">
        <label className="lg-field"><span>Day</span>
          <select value={day} onChange={(e) => setDay(Number(e.target.value))}>{Array.from({ length: 31 }, (_, i) => <option key={i + 1}>{i + 1}</option>)}</select>
        </label>
        <label className="lg-field"><span>Month</span>
          <select value={month} onChange={(e) => setMonth(Number(e.target.value))}>{MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select>
        </label>
      </div>
      <label className="lg-field"><span>Who is it for?</span>
        <select value={forUser} onChange={(e) => setForUser(e.target.value)}>
          <option value="">The whole family</option>
          {members.map((m) => <option key={m.id} value={m.id}>{m.name}{m.relationship ? ` (${m.relationship})` : ''}</option>)}
        </select>
      </label>
      <label className="lg-field"><span>{first}’s own words <span className="lg-muted">(a recorded memory)</span></span>
        <select value={memoryId} onChange={(e) => setMemoryId(e.target.value)}>
          <option value="">— none —</option>
          {memories.map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}
        </select>
        {chosen && <small className="lg-muted">{chosen.excerpt ? `“${chosen.excerpt.slice(0, 220)}”` : chosen.summary}</small>}
      </label>
      <label className="lg-field"><span>A note from the family <span className="lg-muted">(optional)</span></span>
        <textarea rows={3} value={message} onChange={(e) => setMessage(e.target.value)} placeholder={`e.g. ${first} always made kheer on this day.`} />
      </label>
      <ErrorNote message={error} />
      <button className="lg-btn lg-btn--primary" disabled={busy || !title.trim() || (!memoryId && !message.trim())}>{busy ? 'Saving…' : 'Add special day'}</button>
      <p className="lg-small lg-muted">Only real recorded words are used — nothing is made up by the AI.</p>
    </form>
  );
}
