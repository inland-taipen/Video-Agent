// src/components/PipelineStatus.tsx
import React, { useRef } from 'react';
import { PipelineState } from '../types';

interface Props {
  state: PipelineState;
}

const STAGES = [
  { key: 'scriptwriter', label: 'Scriptwriter', icon: '✍️' },
  { key: 'visual_director', label: 'Visual Director', icon: '🎨' },
  { key: 'storyboard', label: 'Storyboard', icon: '🖼' },
  { key: 'done', label: 'Complete', icon: '✅' },
];

export const PipelineStatus: React.FC<Props> = ({ state }) => {
  // Remember the last real stage so an error can be pinned to the step that failed.
  const lastStage = useRef('scriptwriter');
  if (state.stage !== 'error' && state.stage !== 'idle' && STAGES.some((s) => s.key === state.stage)) {
    lastStage.current = state.stage;
  }
  const isError = state.stage === 'error';
  const current = isError ? lastStage.current : state.stage;
  const stageIndex = STAGES.findIndex((s) => s.key === current);

  return (
    <div className="pipeline-status">
      <div className="pipeline-header">
        <span className="pipeline-icon">{isError ? '⚠️' : state.stage === 'done' ? '✅' : '🎬'}</span>
        <span className="pipeline-label">
          {isError ? 'Generation stopped' : state.stage === 'done' ? 'Your storyboard is ready' : 'Creating your storyboard…'}
        </span>
      </div>
      {/* The error text itself is shown once, in the alert below this box. */}
      {!isError && state.message && <p className="pipeline-msg">{state.message}</p>}
      {!isError && (
        <div className="pipeline-track">
          <div className="pipeline-fill" style={{ width: `${state.progress}%` }} />
        </div>
      )}
      <div className="pipeline-stages">
        {STAGES.map((s, i) => {
          const failed = isError && i === stageIndex;
          const done = !failed && (state.stage === 'done' || i < stageIndex);
          const active = !isError && !done && i === stageIndex;
          const cls = failed ? 'stage-dot--error' : done ? 'stage-dot--done' : active ? 'stage-dot--active' : '';
          return (
            <div key={s.key} className={`stage-dot ${cls}`}>
              {failed ? '✕' : done ? '✓' : s.icon} {s.label}
            </div>
          );
        })}
      </div>
    </div>
  );
};
