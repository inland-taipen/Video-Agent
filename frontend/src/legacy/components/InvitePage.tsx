// src/legacy/components/InvitePage.tsx — open a private invite link and join a legacy.
import React, { useEffect, useState } from 'react';
import { Heart } from 'lucide-react';
import { api, InviteInfo, User } from '../api';
import { go, rememberInvite } from '../nav';
import { ErrorNote, Spinner } from './common';

/** Shown to signed-out visitors above the sign-in form. */
export function InviteBanner({ token }: { token: string }) {
  const [info, setInfo] = useState<InviteInfo | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    rememberInvite(token);
    api.invite(token).then(setInfo).catch((e) => { setError(e.message); rememberInvite(null); });
  }, [token]);
  if (error) return <div className="lg-page"><ErrorNote message={error} /></div>;
  if (!info) return null;
  return (
    <div className="lg-card lg-invite-banner">
      <Heart size={20} />
      <div>
        <strong>{info.invited_by || 'Your family'} invited you to {info.persona_name}’s legacy</strong>
        <p className="lg-small lg-muted">Sign in or create an account to join{info.relationship ? ` as ${info.relationship}` : ''}. You’ll be able to {info.role === 'listener' ? 'read their memories, listen to recordings and talk with the AI recreation' : 'add recordings and memories, and talk with the AI recreation'}.</p>
      </div>
    </div>
  );
}

/** Signed in: accept the invite and open the legacy. */
export function AcceptInvite({ token, user }: { token: string; user: User }) {
  const [info, setInfo] = useState<InviteInfo | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.invite(token).then(setInfo).catch((e) => { setError(e.message); rememberInvite(null); }); }, [token]);

  const accept = async () => {
    setBusy(true); setError('');
    try {
      const r = await api.acceptInvite(token);
      rememberInvite(null);
      go(`/p/${r.persona_id}`);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  if (error) return <div className="lg-page"><ErrorNote message={error} /><button className="lg-btn lg-btn--ghost" onClick={() => go('')}>Go to my legacies</button></div>;
  if (!info) return <div className="lg-page"><Spinner label="Opening invite…" /></div>;
  return (
    <div className="lg-page">
      <div className="lg-card lg-invite-accept">
        <Heart size={28} />
        <h2>Join {info.persona_name}’s legacy</h2>
        <p>{info.invited_by || 'A family member'} invited you{info.relationship ? ` as ${info.relationship}` : ''}. You’re signed in as <strong>{user.name}</strong> ({user.email}).</p>
        <div className="lg-actions">
          <button className="lg-btn lg-btn--primary" disabled={busy} onClick={accept}>{busy ? 'Joining…' : 'Join'}</button>
          <button className="lg-btn lg-btn--ghost" onClick={() => { rememberInvite(null); go(''); }}>Not now</button>
        </div>
      </div>
    </div>
  );
}
