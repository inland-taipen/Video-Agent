// src/legacy/LegacyApp.tsx — Digital Legacy section: auth gate + hash routing.
import React, { useCallback, useEffect, useState } from 'react';
import { CircleUser, LogOut } from 'lucide-react';
import { api, Capabilities, getToken, setToken, setUnauthorizedHandler, User } from './api';
import { AccountPage } from './components/AccountPage';
import { AuthScreen } from './components/AuthScreen';
import { ChatScreen } from './components/ChatScreen';
import { AcceptInvite, InviteBanner } from './components/InvitePage';
import { CreatePersona } from './components/CreatePersona';
import { PersonaList } from './components/PersonaList';
import { PersonaProfile } from './components/PersonaProfile';
import { Spinner } from './components/common';
import { TodayBanner } from './components/TodayBanner';
import { go, parseRoute, pendingInvite, Route } from './nav';
import './legacy.css';

export default function LegacyApp() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(!!getToken());
  const [caps, setCaps] = useState<Capabilities | null>(null);

  useEffect(() => {
    const onHash = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const signOut = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(signOut);
    api.capabilities().then(setCaps).catch(() => setCaps(null));
    if (!getToken()) return;
    api.me().then(setUser).catch(() => setToken(null)).finally(() => setChecking(false));
  }, [signOut]);

  if (checking) return <div className="lg lg-center"><Spinner label="Loading…" /></div>;

  if (!user) {
    return (
      <div className="lg">
        {route.name === 'invite' && <InviteBanner token={route.token} />}
        <AuthScreen onSignedIn={(token, u) => {
          setToken(token); setUser(u);
          const inv = pendingInvite();
          if (inv && route.name !== 'invite') go(`/invite/${inv}`);
        }} />
      </div>
    );
  }

  return (
    <div className="lg">
      <div className="lg-userbar">
        <span>Signed in as <strong>{user.name}</strong></span>
        <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={() => go('/account')}><CircleUser size={14} /> Account</button>
        <button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={() => { api.logout().catch(() => undefined); signOut(); }}>
          <LogOut size={14} /> Sign out
        </button>
      </div>
      {route.name === 'home' && <><TodayBanner /><PersonaList caps={caps} /></>}
      {route.name === 'account' && <AccountPage user={user} onDeleted={() => { setToken(null); setUser(null); go(''); }} />}
      {route.name === 'invite' && <AcceptInvite token={route.token} user={user} />}
      {route.name === 'chat' && <ChatScreen key={route.id} id={route.id} />}
      {route.name === 'new' && <CreatePersona caps={caps} />}
      {(route.name === 'persona' || route.name === 'call') && (
        <PersonaProfile key={route.id} id={route.id} tab={route.name === 'persona' ? route.tab : 'memories'} inCall={route.name === 'call'} caps={caps} user={user} />
      )}
    </div>
  );
}
