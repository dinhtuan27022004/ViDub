import type { CSSProperties } from 'react';

import classes from './Jobs.module.css';
import type { JobsViewState } from './jobsList';

const CARDS = 6;
const ROWS = 6;

function Bone({ style, className }: { style?: CSSProperties; className?: string }) {
  return <span className={className ? `vd-skeleton ${className}` : 'vd-skeleton'} style={{ display: 'block', ...style }} />;
}

/**
 * Khung chờ của Dự án của tôi khi danh sách đang tải lần đầu (prototype JobsGold.dc.html): giữ đúng bố cục lưới (thẻ:
 * ảnh thu nhỏ, tên hai dòng, ngôn ngữ, chân thẻ có ba nút) hoặc bảng, để trang không nhảy khi dữ liệu về.
 */
export function JobsSkeleton({ layout }: { layout: JobsViewState['layout'] }) {
  return (
    <div role="status" aria-live="polite" aria-busy="true">
      <span className="vd-sr-only">Đang tải danh sách dự án…</span>
      {layout === 'rows' ? (
        <div className={classes.tableBox} aria-hidden="true">
          {Array.from({ length: ROWS }, (_, i) => (
            <div key={i} className={classes.skelRow}>
              <Bone style={{ width: 128, height: 72, borderRadius: 10, flex: 'none' }} />
              <div className={classes.skelLines}>
                <Bone style={{ height: 16, width: '60%' }} />
                <Bone style={{ height: 14, width: '30%' }} />
              </div>
              <Bone style={{ width: 140, height: 30, borderRadius: 999, flex: 'none' }} />
              <Bone style={{ width: 156, height: 44, borderRadius: 12, flex: 'none' }} />
            </div>
          ))}
        </div>
      ) : (
        <div className={classes.grid} aria-hidden="true">
          {Array.from({ length: CARDS }, (_, i) => (
            <div key={i} className={classes.skelCard}>
              <Bone className={classes.skelThumb} />
              <div className={classes.body}>
                <div className={classes.skelLines}>
                  <Bone style={{ height: 20 }} />
                  <Bone style={{ height: 20, width: '70%' }} />
                </div>
                <Bone style={{ height: 14, width: '35%' }} />
                <div className={classes.footer}>
                  <div className={classes.skelLines}>
                    <Bone style={{ height: 14, width: 40 }} />
                    <Bone style={{ height: 14, width: 120 }} />
                  </div>
                  <span className={classes.footActions}>
                    <Bone style={{ width: 44, height: 44, borderRadius: 12 }} />
                    <Bone style={{ width: 44, height: 44, borderRadius: 12 }} />
                    <Bone style={{ width: 44, height: 44, borderRadius: 12 }} />
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
