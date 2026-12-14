// src/components/ExportPanel.tsx
import React, { useState, useEffect } from 'react';
import { StoryboardFrame, ExportStatus } from '../types';

// Same-origin by default: the backend serves this app. Never fall back to localhost —
// on a deployed site that would point at the visitor's own computer.
const BACKEND_URL = import.meta.env.VITE_BACKEND_URL || '';

interface Props {
  frames: StoryboardFrame[];
}

export const ExportPanel: React.FC<Props> = ({ frames }) => {
  const [status, setStatus] = useState<ExportStatus | null>(null);
  const [isExporting, setIsExporting] = useState(false);
  const [error, setError] = useState('');
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);

  // Check backend health on mount
  useEffect(() => {
    fetch(`${BACKEND_URL}/api/health`)
      .then((r) => r.ok ? r.json() : Promise.reject())
      .then(() => setBackendOnline(true))
      .catch(() => setBackendOnline(false));
  }, []);

  // Poll status
  useEffect(() => {
    if (!status || status.status === 'completed' || status.status === 'failed') return;
    let misses = 0;
    const id = setInterval(async () => {
      try {
        const r = await fetch(`${BACKEND_URL}/api/export/status/${status.task_id}`);
        if (r.status === 404) {
          // The server restarted (free hosts sleep) and forgot the job — stop polling.
          clearInterval(id);
          setStatus(null);
          setIsExporting(false);
          setError('The server restarted and lost this export. Please click Export again.');
          return;
        }
        if (!r.ok) throw new Error(`status ${r.status}`);
        misses = 0;
        const data: ExportStatus = await r.json();
        setStatus(data);
        if (data.status === 'completed' || data.status === 'failed') {
          setIsExporting(false);
          clearInterval(id);
        }
      } catch {
        // Network blips are fine; give up after ~1 minute of failures.
        if (++misses >= 30) {
          clearInterval(id);
          setIsExporting(false);
          setError('Lost contact with the server while exporting. Please try again.');
        }
      }
    }, 2000);
    return () => clearInterval(id);
  }, [status]);

  const handleExport = async () => {
    if (!frames.length) return;
    setError('');
    setIsExporting(true);
    setStatus(null);

    try {
      const payload = {
        frames,
        global_seed: frames[0]?.scene.seed ?? 42,
        title: 'My Story',
      };
      const r = await fetch(`${BACKEND_URL}/api/export`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!r.ok) {
        if (r.status === 429) throw new Error('Too many exports right now — please wait a minute and try again.');
        let detail = '';
        try { detail = (await r.json()).detail; } catch { detail = await r.text(); }
        throw new Error(`Export failed: ${typeof detail === 'string' ? detail : JSON.stringify(detail)}`);
      }
      const data: ExportStatus = await r.json();
      setStatus(data);
      if (data.status === 'completed') setIsExporting(false);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : String(err));
      setIsExporting(false);
    }
  };

  const downloadUrl = status?.download_url
    ? `${BACKEND_URL}${status.download_url}`
    : null;

  return (
    <div className="export-panel">
      <h3 className="section-title">📥 Export MP4</h3>

      {backendOnline === false && (
        <div className="alert alert--warn">
          ⚠️ Can't reach the video server right now. It may be waking up — wait a minute and reload the page.
        </div>
      )}

      <p className="export-desc">
        Compile all scenes into a single H.264/AAC MP4 with Ken Burns effects and narration audio.
      </p>

      <button
        className="btn-export"
        onClick={handleExport}
        disabled={isExporting || !frames.length || backendOnline === false}
      >
        {isExporting ? (
          <span className="btn-spinner"><span className="spinner" /> Exporting…</span>
        ) : (
          '🎬 Export Video'
        )}
      </button>

      {error && <p className="export-error">❌ {error}</p>}

      {status && (
        <div className="export-status">
          <div className="export-progress-bar">
            <div
              className={`export-progress-fill ${status.status === 'failed' ? 'failed' : ''}`}
              style={{ width: `${status.progress}%` }}
            />
          </div>
          <p className="export-message">
            {status.status === 'failed' ? `❌ ${status.error}` : status.message}
          </p>

          {status.status === 'completed' && downloadUrl && (
            <a href={downloadUrl} download="story_video.mp4" className="btn-download">
              ⬇ Download MP4
            </a>
          )}
        </div>
      )}

      {frames.length > 0 && (
        <div className="export-meta">
          <span>{frames.length} scenes</span>
          <span>{frames.reduce((s, f) => s + (f.scene.duration ?? 3), 0)}s total</span>
          <span>1024×576 · H.264</span>
        </div>
      )}
    </div>
  );
};
