// src/legacy/components/tabs/FamilyTab.tsx — who can access this legacy; invites are private links.
import React, { useEffect, useState } from 'react';
import { Check, Copy, Link2, MessageCircle, UserPlus } from 'lucide-react';
import { api, Member, Persona, Role, User } from '../../api';
import { ErrorNote, Spinner } from '../common';

const ROLE_HELP: Record<Role, string> = {
  owner: 'Everything, including inviting family and deleting the legacy',
  editor: 'Add recordings, photos and special days, edit memories, and talk',
  listener: 'View memories and photos, listen to recordings, and talk',
};

const isPlaceholder = (email: string | null) => !!email && email.endsWith('@invite.local');

export function inviteUrl(token: string) {
  return `${window.location.origin}${window.location.pathname}#/legacy/invite/${token}`;
}

export function InviteLinkBox({ token, personaName, who }: { token: string; personaName: string; who: string }) {
  const [copied, setCopied] = useState(false);
  const url = inviteUrl(token);
  const message = `${who ? `${who}, you're` : "You're"} invited to ${personaName}'s family legacy — their memories, recordings and stories. Open this private link to join: ${url}`;
  const copy = async () => {
    try { await navigator.clipboard.writeText(url); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* select manually */ }
  };
  return (
    <div className="lg-invite-box">
      <p className="lg-small"><strong>Send this private link</strong> — it works once, for one person. Anyone with it can join, so share it only with them.</p>
      <input className="lg-input" readOnly value={url} onFocus={(e) => e.target.select()} aria-label="Invite link" />
      <div className="lg-actions">
        <button type="button" className="lg-btn lg-btn--primary lg-btn--sm" onClick={copy}>{copied ? <><Check size={14} /> Copied</> : <><Copy size={14} /> Copy link</>}</button>
        <a className="lg-btn lg-btn--ghost lg-btn--sm" href={`https://wa.me/?text=${encodeURIComponent(message)}`} target="_blank" rel="noreferrer">
          <MessageCircle size={14} /> Send on WhatsApp
        </a>
      </div>
    </div>
  );
}

export function FamilyTab({ persona, user }: { persona: Persona; user: User }) {
  const [items, setItems] = useState<Member[] | null>(null);
  const [error, setError] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('listener');
  const [relationship, setRelationship] = useState('');
  const [newLink, setNewLink] = useState<{ token: string; who: string } | null>(null);
  const [linkFor, setLinkFor] = useState<{ email: string; token: string; who: string } | null>(null);
  const isOwner = persona.role === 'owner';
  const first = persona.name.split(' ')[0];

  const load = () => api.members(persona.id).then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [persona.id]);

  const act = async (fn: () => Promise<unknown>) => {
    setError('');
    try { await fn(); await load(); } catch (e) { setError((e as Error).message); }
  };

  const invite = (e: React.FormEvent) => {
    e.preventDefault();
    void act(async () => {
      const r = await api.addMember(persona.id, { email, role, relationship });
      setNewLink({ token: r.invite_token, who: '' });
      setEmail(''); setRelationship('');
    });
  };

  const label = (m: Member) => m.name || (isPlaceholder(m.email) ? (m.relationship || 'Invited by link') : m.email) || m.relationship || 'Family member';

  return (
    <div className="lg-two">
      <div>
        <h3>People with access</h3>
        <ErrorNote message={error} />
        {!items && <Spinner />}
        <ul className="lg-members">
          {items?.map((m, i) => (
            <li key={m.email || i} className="lg-card lg-member">
              <div className="lg-member__main">
                <strong>{label(m)}</strong>{m.email && m.email === user.email && <span className="lg-muted"> (you)</span>}
                <div className="lg-small lg-muted">
                  {m.relationship && m.name && `${m.relationship} · `}{m.joined ? 'joined' : 'invited — hasn’t opened the link yet'}
                  {isOwner && m.name && m.email && !isPlaceholder(m.email) && ` · ${m.email}`}
                </div>
                {linkFor && linkFor.email === m.email && <InviteLinkBox token={linkFor.token} personaName={persona.name} who={linkFor.who} />}
              </div>
              {isOwner && m.email && m.email !== user.email ? (
                <span className="lg-actions">
                  {!m.joined && (
                    <button className="lg-btn lg-btn--ghost lg-btn--sm" title="Makes a new link; the old one stops working"
                      onClick={() => act(async () => { const r = await api.reissueInvite(persona.id, m.email!); setLinkFor({ email: m.email!, token: r.token, who: '' }); })}>
                      <Link2 size={14} /> Invite link
                    </button>
                  )}
                  <select value={m.role} onChange={(e) => act(() => api.changeMember(persona.id, m.email!, e.target.value as Role))} aria-label="Role">
                    <option value="listener">Listener</option><option value="editor">Editor</option><option value="owner">Owner</option>
                  </select>
                  <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={() => act(() => api.removeMember(persona.id, m.email!))}>Remove</button>
                </span>
              ) : <span className="lg-pill lg-pill--muted">{m.role}</span>}
            </li>
          ))}
        </ul>
      </div>
      <div>
        {isOwner ? (
          <form className="lg-card lg-form" onSubmit={invite}>
            <h3><UserPlus size={18} /> Invite a family member</h3>
            <label className="lg-field"><span>Their relationship to {first}</span>
              <input required value={relationship} onChange={(e) => setRelationship(e.target.value)} placeholder="e.g. grandson Rahul" />
            </label>
            <label className="lg-field"><span>Their email <span className="lg-muted">(optional — just for your list)</span></span>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label className="lg-field"><span>Access</span>
              <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
                <option value="listener">Listener</option><option value="editor">Editor</option><option value="owner">Owner</option>
              </select>
              <small className="lg-muted">{ROLE_HELP[role]}</small>
            </label>
            <button className="lg-btn lg-btn--primary">Create invite link</button>
            {newLink && <InviteLinkBox token={newLink.token} personaName={persona.name} who={newLink.who} />}
          </form>
        ) : (
          <div className="lg-card"><p>Only owners can invite family members. Your access: <strong>{persona.role}</strong> — {ROLE_HELP[persona.role]}.</p></div>
        )}
        <p className="lg-small lg-muted lg-gap">Each person’s conversations are private to them. Saved moments are shared with the whole family.</p>
      </div>
    </div>
  );
}
