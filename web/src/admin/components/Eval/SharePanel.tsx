import { Button, Textarea, TextInput } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';

import type { MosSet } from '@/api/adminEval';
import { IconCheck } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';

import { TechDetails } from '../TechDetails';

import classes from './Eval.module.css';
import { inviteText, surveyUrl } from './evalModel';

const HOW_IT_WORKS = [
  'Người nghe mở link là làm được ngay, không cần tài khoản. Biệt danh không bắt buộc.',
  'Mỗi đoạn nghe có tối đa 3 câu hỏi: giọng có tự nhiên không, có giống giọng gốc không, có khớp khẩu hình không. Câu thứ ba chỉ hỏi khi đoạn nghe có kèm video. Chấm từ 1 (Rất kém) đến 5 (Rất tốt).',
  'Câu trả lời được lưu ngay sau mỗi đoạn. Bỏ dở rồi mở lại link trên cùng máy vẫn làm tiếp được.',
  'Thứ tự đoạn nghe được xáo riêng cho từng người. Tên giọng không hiện ở đâu trên trang khảo sát.',
  'Mọi đoạn nghe có âm lượng như nhau, nên to hay nhỏ không làm lệch điểm.',
  'Đoạn nghe được lưu riêng, nên xoá video gốc không làm mất khảo sát.',
];

/** Tab Chia sẻ link: link, lời mời mẫu (chép một chạm) và cách khảo sát hoạt động. */
export function SharePanel({ set }: { set: MosSet }) {
  const [copied, setCopied] = useState<'link' | 'invite' | null>(null);
  const timer = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    },
    [],
  );
  const link = surveyUrl(set);
  const invite = inviteText(set, link);
  const copy = (what: 'link' | 'invite', text: string) => {
    void navigator.clipboard.writeText(text).catch(() => undefined);
    setCopied(what);
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopied(null), 2000);
  };

  return (
    <section aria-label="Chia sẻ link khảo sát" className={`${classes.card} ${classes.fade}`}>
      {set.status === 'open' ? (
        <div className={classes.stack}>
          <h2 className={classes.h2Big}>Gửi link này cho người nghe</h2>
          <div className={classes.shareRow}>
            <TextInput
              className={`${classes.shareInput} ${classes.field}`}
              size="lg"
              label="Link khảo sát"
              readOnly
              value={link}
              onFocus={(e) => e.currentTarget.select()}
            />
            <Button
              size="lg"
              variant={copied === 'link' ? 'default' : 'filled'}
              className={copied === 'link' ? `${classes.btnStrong} ${classes.btnOn}` : undefined}
              leftSection={copied === 'link' ? <IconCheck size={18} /> : null}
              onClick={() => copy('link', link)}
            >
              {copied === 'link' ? 'Đã chép' : 'Sao chép link'}
            </Button>
          </div>
          <div>
            <Textarea
              className={`${classes.field} ${classes.invite}`}
              label="Lời mời mẫu"
              readOnly
              value={invite}
              autosize
              minRows={4}
            />
            <Button
              variant="default"
              className={`${classes.inviteBtn} ${classes.btnStrong}${copied === 'invite' ? ` ${classes.btnOn}` : ''}`}
              leftSection={copied === 'invite' ? <IconCheck size={16} /> : null}
              onClick={() => copy('invite', invite)}
            >
              {copied === 'invite' ? 'Đã chép lời mời' : 'Chép lời mời'}
            </Button>
          </div>
          <p role="status" className={classes.shareStatus}>
            {copied === 'link'
              ? 'Đã chép link. Bạn dán vào tin nhắn để gửi cho người nghe.'
              : copied === 'invite'
                ? 'Đã chép lời mời kèm link. Bạn dán vào nhóm chat hoặc email.'
                : ''}
          </p>
        </div>
      ) : (
        <Notice tone="neutral" title={`${set.name} đã đóng`}>
          Khảo sát đã đóng nên không nhận người nghe mới, không có link để chia sẻ.
        </Notice>
      )}
      <h3 id="how-title" className={classes.h3}>
        Cách khảo sát hoạt động
      </h3>
      <ul aria-labelledby="how-title" className={classes.list}>
        {HOW_IT_WORKS.map((t, i) => (
          <li
            key={t}
            className={`${classes.howItem} ${classes.fade}`}
            style={{ animationDelay: `calc(var(--vd-motion-k) * ${80 + i * 50}ms)` }}
          >
            <span aria-hidden="true" className={classes.howIcon}>
              <IconCheck size={14} />
            </span>
            <span>{t}</span>
          </li>
        ))}
      </ul>
      <TechDetails
        lines={[
          `${set.id} · ${set.link}`,
          'session_id lưu trong localStorage · GET phiên trả rated_item_ids',
          'POST /api/v1/eval/mos/sessions · POST /api/v1/eval/mos/sessions/{session_id}/ratings',
          'GET /api/v1/eval/mos/items/{item_id}/audio?session= · không lộ tên hệ thống trong trang, header hay tên file',
          'naturalness, similarity, sync: 1 đến 5',
        ]}
      />
    </section>
  );
}
