import { useHealth } from '../hooks/useHealth';
import { useNow } from '../hooks/useNow';

import { Notice } from './Notice';

export interface HealthBannerProps {
  /** Tài khoản đang có video xếp hàng hoặc đang xử lý (đổi câu giải thích). */
  hasActiveJobs?: boolean;
  className?: string;
}

function Countdown({ nextCheckAt }: { nextCheckAt: number | null }) {
  const now = useNow(1000);
  if (nextCheckAt === null) return null;
  const seconds = Math.max(1, Math.ceil((nextCheckAt - now) / 1000));
  return <>Tự kiểm tra lại sau {seconds} giây</>;
}

/**
 * Banner sức khoẻ hệ thống cho trang người dùng (F39, đặt ở Dự án của tôi): chỉ hiện khi /health báo vấn đề,
 * bằng lời, không có tên thành phần hay mã lỗi; tự tắt khi hệ thống ổn lại. Không có vai trò live vì số
 * đếm ngược đổi mỗi giây.
 */
export function HealthBanner({ hasActiveJobs = false, className }: HealthBannerProps) {
  const health = useHealth();
  if (health.status !== 'degraded' && health.status !== 'down') return null;
  const down = health.status === 'down';
  const title = down ? 'Hệ thống đang tạm gián đoạn' : 'Hệ thống đang chậm, video mới sẽ chờ lâu hơn';
  let text: string;
  if (down) {
    text = 'Video và credit của bạn vẫn an toàn. Bạn đợi ít phút rồi tải lại trang nhé.';
  } else if (hasActiveJobs) {
    text =
      'Video của bạn vẫn an toàn. Khi hệ thống ổn định lại, các video đang chờ sẽ tự chạy tiếp, bạn không cần làm gì thêm.';
  } else {
    text = 'Bạn vẫn tải video lên được. Khi hệ thống ổn định lại, video sẽ tự chạy, bạn không cần làm gì thêm.';
  }
  return (
    <Notice
      tone="warning"
      role="none"
      title={title}
      aside={<Countdown nextCheckAt={health.nextCheckAt} />}
      className={className}
    >
      {text}
    </Notice>
  );
}
