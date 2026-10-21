import type { ReactNode } from 'react';

import classes from './Editor.module.css';
import { EDITOR_LAYOUTS, type EditorLayout } from './editorLayout';

function LayoutIcon({ layout }: { layout: EditorLayout }) {
  const paths: Record<EditorLayout, ReactNode> = {
    table: (
      <>
        <rect x="3" y="4" width="18" height="16" rx="2" />
        <path d="M14 4v16M14 9h7M14 14h7" />
      </>
    ),
    script: <path d="M9 6h12M9 12h12M9 18h8M4 6h.01M4 12h.01M4 18h.01" />,
    focus: (
      <>
        <rect x="3" y="4" width="18" height="11" rx="2" />
        <path d="M7 19h10" />
      </>
    ),
  };
  return (
    <svg
      width={18}
      height={18}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.9}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {paths[layout]}
    </svg>
  );
}

/** Nhóm nút đổi bố cục trang Duyệt phụ đề: Bảng · Kịch bản · Từng câu. */
export function LayoutSwitch({ value, onChange }: { value: EditorLayout; onChange: (layout: EditorLayout) => void }) {
  return (
    <div className={classes.layoutWrap}>
      <span id="layout-label" className={classes.layoutLabel}>
        Bố cục
      </span>
      <div role="group" aria-labelledby="layout-label" className={classes.layoutGroup}>
        {EDITOR_LAYOUTS.map((item) => (
          <button
            key={item.value}
            type="button"
            className={classes.layoutOpt}
            aria-pressed={item.value === value}
            onClick={() => onChange(item.value)}
          >
            <LayoutIcon layout={item.value} />
            <span>{item.label}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
