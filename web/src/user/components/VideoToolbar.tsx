import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import { IconArrowLeft } from '@/shared/components/icons';
import { paths } from '@/shared/routes';

import classes from './VideoToolbar.module.css';

export interface VideoToolbarProps {
  jobId: string;
  /** Tên công cụ đang mở ("Nhân vật và giọng", "Sửa phụ đề"). */
  tool: string;
  /** Một dòng giải thích ngắn dưới tên công cụ. */
  hint?: string;
  /** Nút chính của trang, căn phải. */
  action?: ReactNode;
}

/**
 * Thanh đầu trang của công cụ chỉnh sửa một video (docs/adr/1010): nút quay về trang video, tên công cụ và nút chính.
 * Thay thanh hành trình 4 bước: video đã lồng tiếng xong trước, các trang Thông tin nhân vật và Duyệt phụ đề là công
 * cụ mở từ ngăn kéo Cài đặt của trang video.
 */
export function VideoToolbar({ jobId, tool, hint, action }: VideoToolbarProps) {
  return (
    <div className={classes.row}>
      <Link to={paths.jobResult(jobId)} className={classes.back}>
        <IconArrowLeft size={18} />
        <span>Về video</span>
      </Link>
      <div className={classes.title}>
        <h2 className={classes.tool}>{tool}</h2>
        {hint ? <p className={classes.hint}>{hint}</p> : null}
      </div>
      {action ? <div className={classes.action}>{action}</div> : null}
    </div>
  );
}
