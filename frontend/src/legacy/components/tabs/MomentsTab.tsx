// src/legacy/components/tabs/MomentsTab.tsx — answers the family saved from conversations.
import React, { useEffect, useState } from 'react';
import { Bookmark, MessageSquareText, Trash2 } from 'lucide-react';
import { api, Moment, Persona } from '../../api';
import { go } from '../../nav';
import { ListenButton } from '../ChatScreen';
import { ErrorNote, Spinner } from '../common';

export function MomentsTab({ persona }: { persona: Persona }) {
  const [items, setItems] = useState<Moment[] | null>(null);
  const [error, setError] = useState('');
  const first = persona.name.split(' ')[0];
  const load = () => api.moments(persona.id).then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [persona.id]);

  const remove = async (id: string) => {
    try { await api.deleteMoment(id); await load(); } catch (e) { setError((e as Error).message); }
  };

  return (
    <div className="lg-stack">
      <p className="lg-muted">Answers from conversations with {first}’s AI recreation that someone in the family wanted to keep. Everyone with access can see them.</p>
      <ErrorNote message={error} onRetry={load} />
      {!items && !error && <Spinner />}
      {items?.length === 0 && (
        <div className="lg-card lg-empty">
          <Bookmark size={28} />
          <p>No saved moments yet. In a typed chat or in <em>Past conversations</em>, press <strong>Save moment</strong> under an answer you love.</p>
          <button className="lg-btn lg-btn--primary" onClick={() => go(`/p/${persona.id}/chat`)}><MessageSquareText size={16} /> Chat with {first}</button>
        </div>
      )}
      {items?.map((m) => (
        <article key={m.id} className="lg-card lg-moment">
          {m.question && <p className="lg-moment__q">“{m.question}”</p>}
          <blockquote className="lg-moment__a">{m.text}</blockquote>
          {m.note && <p className="lg-small">{m.note}</p>}
          <div className="lg-moment__foot">
            <span className="lg-small lg-muted">Saved by {m.mine ? 'you' : m.saved_by || 'a family member'} · {new Date(m.created_at).toLocaleDateString()} · AI-generated from recorded memories</span>
            <span className="lg-actions">
              <ListenButton persona={persona} text={m.text} />
              {m.can_delete && <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={() => remove(m.id)} aria-label="Remove moment"><Trash2 size={14} /></button>}
            </span>
          </div>
        </article>
      ))}
    </div>
  );
}
