// src/legacy/components/AccountPage.tsx — account details and deletion.
import React, { useState } from 'react';
import { ArrowLeft, Trash2 } from 'lucide-react';
import { api, User } from '../api';
import { go } from '../nav';
import { ErrorNote } from './common';

export function AccountPage({ user, onDeleted }: { user: User; onDeleted: () => void }) {
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const del = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError('');
    try { await api.deleteAccount(password); onDeleted(); } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="lg-page lg-stack">
      <button className="lg-btn lg-btn--ghost lg-btn--sm lg-back" onClick={() => go('')}><ArrowLeft size={14} /> My legacies</button>
      <section className="lg-card">
        <h2>Your account</h2>
        <p><strong>{user.name}</strong> · {user.email}</p>
        <p className="lg-small lg-muted">To keep a copy of a legacy — recordings, transcripts, memories, photos and the biography — open it and use
          <em> Download everything</em> in the <em>Settings</em> tab.</p>
      </section>
      <section className="lg-card lg-danger">
        <h3><Trash2 size={18} /> Delete my account</h3>
        <ul className="lg-bullets lg-small">
          <li>Your sign-in and your private conversations are deleted.</li>
          <li>Legacies where you are the only member are deleted completely, including their recordings.</li>
          <li>In legacies shared with family, what you added (recordings, memories, photos) stays for them, shown as from a “Former member”.</li>
          <li>If you’re the only owner of a shared legacy, first make someone else an owner in its Family tab.</li>
        </ul>
        {!confirm ? (
          <button className="lg-btn lg-btn--danger" onClick={() => setConfirm(true)}>Delete my account…</button>
        ) : (
          <form className="lg-form" onSubmit={del}>
            <label className="lg-field"><span>Enter your password to confirm</span>
              <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            </label>
            <ErrorNote message={error} />
            <div className="lg-actions">
              <button className="lg-btn lg-btn--danger" disabled={busy || !password}>{busy ? 'Deleting…' : 'Delete permanently'}</button>
              <button type="button" className="lg-btn lg-btn--ghost" onClick={() => { setConfirm(false); setPassword(''); setError(''); }}>Cancel</button>
            </div>
          </form>
        )}
      </section>
    </div>
  );
}
