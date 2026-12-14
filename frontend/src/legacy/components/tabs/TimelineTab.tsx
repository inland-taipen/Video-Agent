// src/legacy/components/tabs/TimelineTab.tsx — memories and family photos, decade by decade.
import React, { useEffect, useRef, useState } from 'react';
import { ImagePlus, Trash2 } from 'lucide-react';
import { api, Persona, Photo, Timeline } from '../../api';
import { ErrorNote, OriginalClip, Spinner, useAuthedUrl } from '../common';

export function TimelineTab({ persona }: { persona: Persona }) {
  const [tl, setTl] = useState<Timeline | null>(null);
  const [error, setError] = useState('');
  const canEdit = persona.role !== 'listener';
  const load = () => api.timeline(persona.id).then(setTl).catch((e) => setError(e.message));
  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [persona.id]);

  const empty = tl && tl.decades.every((d) => !d.items.length);
  return (
    <div className="lg-stack">
      {canEdit && <AddPhoto persona={persona} onAdded={load} />}
      <ErrorNote message={error} onRetry={load} />
      {!tl && !error && <Spinner />}
      {empty && <div className="lg-card lg-empty"><p>Nothing on the timeline yet. Memories appear here once recordings are processed; photos can be added above.</p></div>}
      {tl?.decades.filter((d) => d.items.length).map((d) => (
        <section key={d.decade ?? 'undated'} className="lg-decade">
          <h3 className="lg-decade__title">
            {d.decade ? `${d.decade}s` : 'Undated'}
            {d.decade && tl.born ? <span className="lg-muted lg-small"> · age {Math.max(0, d.decade - tl.born)}–{d.decade - tl.born + 9}</span> : null}
          </h3>
          <div className="lg-decade__items">
            {d.items.map((it) => it.kind === 'photo' && it.photo
              ? <PhotoCard key={it.photo.id} photo={it.photo} canEdit={canEdit} onChanged={load} />
              : it.memory && (
                <article key={it.memory.id} className="lg-card lg-tl-memory">
                  <strong>{it.memory.title}</strong>
                  {it.memory.time_period && <span className="lg-small lg-muted"> · {it.memory.time_period}</span>}
                  <p className="lg-small">{it.memory.summary}</p>
                  {it.memory.excerpt && <blockquote className="lg-small">“{it.memory.excerpt}”</blockquote>}
                  {it.memory.recording_id && it.memory.has_audio && <OriginalClip recordingId={it.memory.recording_id} start={it.memory.start_sec} end={it.memory.end_sec} compact />}
                </article>
              ))}
          </div>
        </section>
      ))}
      {tl && !tl.born && <p className="lg-small lg-muted">Tip: add their birth year (Edit details) so memories like “childhood” or “when he was 12” can be placed on the timeline.</p>}
    </div>
  );
}

function PhotoCard({ photo, canEdit, onChanged }: { photo: Photo; canEdit: boolean; onChanged: () => void }) {
  const { url } = useAuthedUrl(`/photos/${photo.id}/file`);
  const [editing, setEditing] = useState(false);
  const [caption, setCaption] = useState(photo.caption);
  const [year, setYear] = useState(photo.year ? String(photo.year) : '');
  const save = async () => {
    await api.editPhoto(photo.id, { caption, year: year ? Number(year) : null }).catch(() => undefined);
    setEditing(false); onChanged();
  };
  return (
    <figure className="lg-card lg-photo">
      {url ? <img src={url} alt={photo.caption || 'Family photo'} loading="lazy" /> : <div className="lg-photo__ph"><Spinner /></div>}
      {editing ? (
        <div className="lg-form">
          <input className="lg-input" value={caption} onChange={(e) => setCaption(e.target.value)} placeholder="Caption" />
          <input className="lg-input" value={year} onChange={(e) => setYear(e.target.value.replace(/\D/g, '').slice(0, 4))} placeholder="Year" inputMode="numeric" />
          <div className="lg-actions"><button className="lg-btn lg-btn--primary lg-btn--sm" onClick={save}>Save</button><button className="lg-btn lg-btn--ghost lg-btn--sm" onClick={() => setEditing(false)}>Cancel</button></div>
        </div>
      ) : (
        <figcaption>
          <span>{photo.caption || <span className="lg-muted">No caption</span>}{photo.year ? ` · ${photo.year}` : ''}</span>
          {canEdit && (
            <span className="lg-actions">
              <button className="lg-link lg-small" onClick={() => setEditing(true)}>Edit</button>
              <button className="lg-icon-btn" aria-label="Delete photo" onClick={async () => { if (window.confirm('Delete this photo?')) { await api.deletePhoto(photo.id).catch(() => undefined); onChanged(); } }}><Trash2 size={14} /></button>
            </span>
          )}
        </figcaption>
      )}
    </figure>
  );
}

function AddPhoto({ persona, onAdded }: { persona: Persona; onAdded: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [caption, setCaption] = useState('');
  const [year, setYear] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true); setError('');
    const f = new FormData();
    f.append('file', file); f.append('caption', caption);
    if (year) f.append('year', year);
    try {
      await api.addPhoto(persona.id, f);
      setFile(null); setCaption(''); setYear('');
      if (input.current) input.current.value = '';
      onAdded();
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  };
  return (
    <form className="lg-card lg-add-photo" onSubmit={submit}>
      <ImagePlus size={20} />
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setFile(e.target.files?.[0] || null)} aria-label="Photo" />
      <input className="lg-input" value={caption} onChange={(e) => setCaption(e.target.value)} placeholder="Caption, e.g. Wedding in Nashik" aria-label="Caption" />
      <input className="lg-input lg-input--year" value={year} onChange={(e) => setYear(e.target.value.replace(/\D/g, '').slice(0, 4))} placeholder="Year" inputMode="numeric" aria-label="Year" />
      <button className="lg-btn lg-btn--primary lg-btn--sm" disabled={!file || busy}>{busy ? 'Uploading…' : 'Add photo'}</button>
      {error && <ErrorNote message={error} />}
    </form>
  );
}
