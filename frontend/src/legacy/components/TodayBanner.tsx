// src/legacy/components/TodayBanner.tsx — special-day messages that fall on today's date.
import React, { useEffect, useState } from 'react';
import { CalendarHeart, X } from 'lucide-react';
import { api, Occasion } from '../api';
import { go } from '../nav';

export function TodayBanner() {
  const [items, setItems] = useState<Occasion[]>([]);
  const [hidden, setHidden] = useState<string[]>(() => {
    try { return JSON.parse(sessionStorage.getItem('legacy.todayHidden') || '[]'); } catch { return []; }
  });
  useEffect(() => { api.today().then(setItems).catch(() => setItems([])); }, []);
  const visible = items.filter((o) => !hidden.includes(o.id));
  if (!visible.length) return null;
  const hide = (id: string) => {
    const next = [...hidden, id];
    setHidden(next);
    try { sessionStorage.setItem('legacy.todayHidden', JSON.stringify(next)); } catch { /* ignore */ }
  };
  return (
    <div className="lg-today">
      {visible.map((o) => (
        <div key={o.id} className="lg-card lg-today__item">
          <CalendarHeart size={22} className="lg-today__icon" />
          <div className="lg-today__body">
            <p className="lg-today__title">Today: {o.title}</p>
            {o.message && <p>{o.message}</p>}
            {o.memory && (
              <blockquote className="lg-today__quote">
                {o.memory.excerpt ? `“${o.memory.excerpt}”` : o.memory.summary}
                <footer>— {o.persona_name}, from “{o.memory.title}”</footer>
              </blockquote>
            )}
            <button className="lg-link" onClick={() => go(`/p/${o.persona_id}`)}>Open {o.persona_name}’s legacy</button>
          </div>
          <button className="lg-icon-btn" aria-label="Dismiss" onClick={() => hide(o.id)}><X size={16} /></button>
        </div>
      ))}
    </div>
  );
}
