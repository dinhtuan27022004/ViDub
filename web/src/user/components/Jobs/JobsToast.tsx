import { Link } from 'react-router-dom';

import { IconAlertCircle, IconCheck, IconClose, IconInfo, IconWarning } from '@/shared/components/icons';

import classes from './Jobs.module.css';
import type { JobMessage } from './jobMessages';

function ToneIcon({ tone }: { tone: JobMessage['tone'] }) {
  switch (tone) {
    case 'success':
      return <IconCheck size={20} strokeWidth={3} className={classes.toastTick} />;
    case 'warning':
      return <IconWarning size={20} strokeWidth={2.4} />;
    case 'danger':
      return <IconAlertCircle size={20} strokeWidth={2.4} />;
    default:
      return <IconInfo size={20} strokeWidth={2.4} />;
  }
}

/**
 * Thông báo nổi góc dưới bên phải (prototype JobsGold.dc.html .toastn): kết quả thao tác vừa làm và video đổi trạng
 * thái. Nền than cố ý luôn tối ở cả hai giao diện. Vùng role="status" luôn có mặt để trình đọc màn hình đọc thông
 * báo mới; thông báo ở lại tới khi bạn đóng hoặc có thông báo khác.
 */
export function JobsToast({ message, onClose }: { message: JobMessage | null; onClose: () => void }) {
  return (
    <div role="status" aria-live="polite" className={classes.toastSlot}>
      {message ? (
        <div
          // Thông báo mới thì chạy lại hiệu ứng bật lên.
          key={`${message.title}|${message.text}`}
          className={`${classes.toast} vd-on-dark`}
          data-tone={message.tone}
        >
          <span aria-hidden="true" className={classes.toastIcon}>
            <ToneIcon tone={message.tone} />
          </span>
          <div className={classes.toastText}>
            <span className={classes.toastTitle}>{message.title}</span>
            <span className={classes.toastBody}>{message.text}</span>
          </div>
          <div className={classes.toastActions}>
            {message.link ? (
              <Link to={message.link.to} className={classes.toastLink}>
                {message.link.label}
              </Link>
            ) : null}
            <button type="button" className={classes.toastClose} aria-label="Đóng thông báo" onClick={onClose}>
              <IconClose size={18} strokeWidth={2.4} />
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
