import { Button, CloseButton, TextInput } from '@mantine/core';
import { useState } from 'react';

import { MOS_RATER_NAME_MAX } from '@/api/mos';
import {
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconEyeOff,
  IconInfo,
} from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';

import classes from '../MosPage.module.css';

import { IconSliders, IconVolume } from './mosIcons';
import { charLength, minutesLeft, type QuestionDef } from './mosLogic';
import { ProgressTicks } from './ProgressTicks';

export interface ResumeInfo {
  raterName: string | null;
  rated: number;
  total: number;
  /** Trạng thái đã chấm của từng bài theo thứ tự (vẽ thanh tiến độ). */
  savedFlags: boolean[];
}

export interface WelcomeStepProps {
  /** Số câu của phiên (30 với bộ chính). */
  total: number;
  questions: readonly QuestionDef[];
  /** Phiên làm dở trên máy này. */
  resume: ResumeInfo | null;
  onContinue: () => void;
  onRestart: () => void;
  /** Đã chọn "Bắt đầu lại từ đầu": số câu lần trước vẫn được giữ. */
  leftOldCount: number | null;
  /** Phiên cũ không còn trên hệ thống. */
  lost: boolean;
  onDismissLost: () => void;
  creating: boolean;
  /** Lỗi khi tạo phiên (câu dễ hiểu). */
  startError: { title: string; text: string } | null;
  onStart: (raterName: string) => void;
}

/** Bước 1 "Bắt đầu": giới thiệu, biệt danh tuỳ chọn, hoặc làm tiếp phần dở trên cùng máy. */
export function WelcomeStep({
  total,
  questions,
  resume,
  onContinue,
  onRestart,
  leftOldCount,
  lost,
  onDismissLost,
  creating,
  startError,
  onStart,
}: WelcomeStepProps) {
  // Câu hỏi khớp khẩu hình chỉ có ở câu thoại kèm đoạn phim; trước khi tạo phiên chưa biết bộ có phim không,
  // nên chỉ đếm các câu hỏi mọi câu thoại đều có.
  const always = questions.filter((q) => q.key !== 'sync');
  const hasSync = always.length < questions.length;
  const [nick, setNick] = useState('');
  const [guideOpen, setGuideOpen] = useState(false);
  const nickCount = charLength(nick);
  const nickTooLong = nickCount > MOS_RATER_NAME_MAX;
  let startNote = 'Bước tiếp theo: kiểm tra tai nghe, mất khoảng 30 giây.';
  if (creating) startNote = `Đang xáo thứ tự ${total} câu riêng cho bạn.`;
  else if (nickTooLong) startNote = 'Rút gọn biệt danh để bắt đầu.';

  if (guideOpen) {
    return (
      <section aria-labelledby="ask-title" className={classes.card}>
        <h2 id="ask-title" className={classes.h2}>
          Bạn sẽ được hỏi gì
        </h2>
        <p className={classes.muted14}>
          Mỗi câu thoại có {always.length} câu hỏi
          {hasSync ? '; câu thoại nào kèm đoạn phim thì có thêm câu hỏi về khớp khẩu hình' : ''}. Bạn chọn một mức từ
          1 (Rất kém) đến 5 (Rất tốt).
        </p>
        <ol className={classes.guideList}>
          {questions.map((q, i) => (
            <li key={q.key} className={classes.guideItem}>
              <span aria-hidden="true" className={classes.num}>
                {i + 1}
              </span>
              <span className={classes.guideText}>
                <span className={classes.strong15}>{q.question}</span>
                {q.key === 'sync' ? <span className={classes.muted13}>Chỉ hỏi khi câu thoại kèm đoạn phim.</span> : null}
                <span className={classes.small14}>{q.tip}</span>
                <span className={classes.muted13}>
                  1: {q.lo} · 5: {q.hi}
                </span>
              </span>
            </li>
          ))}
        </ol>
        <div className={classes.blind}>
          <IconEyeOff size={20} />
          <span>
            <span className={classes.strong15}>Bạn sẽ không biết câu nào được lồng bằng cách nào</span>
            <br />
            Có câu do người thật đọc, có câu do máy lồng. Thứ tự câu được xáo riêng cho từng người và âm lượng đã chỉnh
            bằng nhau, nên bạn cứ trả lời theo những gì mình nghe.
          </span>
        </div>
        <div className={classes.footerRow}>
          <Button
            variant="default"
            size="lg"
            leftSection={<IconChevronLeft size={18} />}
            onClick={() => setGuideOpen(false)}
          >
            Quay lại
          </Button>
        </div>
      </section>
    );
  }

  return (
    <div className={classes.stack}>
      {lost ? (
        <Notice
          tone="warning"
          title="Không tìm thấy phần bạn làm dở"
          actions={<CloseButton size="lg" aria-label="Đóng thông báo" onClick={onDismissLost} />}
        >
          Máy này còn nhớ lần trả lời trước của bạn, nhưng phần đó không còn trên hệ thống, có thể đã được xoá theo yêu
          cầu. Bạn bấm Bắt đầu để làm lại từ câu 1 nhé.
        </Notice>
      ) : null}

      <section aria-labelledby="welcome-title" className={classes.card}>
        <div className={classes.cols}>
          <div className={classes.colWide}>
            <h1 id="welcome-title" className={classes.title}>
              Khảo sát giọng lồng tiếng
            </h1>
            <p className={classes.lead}>
              Nhóm Lồng Tiếng Việt đang thử các cách lồng tiếng Việt tự động cho phim và rất cần đôi tai của bạn. Bạn
              nghe từng câu thoại ngắn rồi trả lời {always.length} câu hỏi, mỗi câu hỏi chọn một mức từ Rất kém đến
              Rất tốt.
            </p>
            <div className={classes.facts}>
              <div className={classes.fact}>
                <span aria-hidden="true" className={classes.factIcon}>
                  <IconVolume size={22} />
                </span>
                <span className={classes.factText}>
                  <span className={classes.factMain}>{total} câu thoại</span>
                  <span className={classes.factSub}>mỗi câu vài giây</span>
                </span>
              </div>
              <div className={classes.fact}>
                <span aria-hidden="true" className={classes.factIcon}>
                  <IconClock size={22} />
                </span>
                <span className={classes.factText}>
                  <span className={classes.factMain}>Khoảng {minutesLeft(total)} phút</span>
                  <span className={classes.factSub}>chia làm nhiều lần cũng được</span>
                </span>
              </div>
              <div className={classes.fact}>
                <span aria-hidden="true" className={classes.factIcon}>
                  <IconSliders size={22} />
                </span>
                <span className={classes.factText}>
                  <span className={classes.factMain}>{always.length} câu hỏi</span>
                  <span className={classes.factSub}>chọn mức từ 1 đến 5</span>
                </span>
              </div>
            </div>

            <h2 className={`${classes.h2} ${classes.beforeTitle}`}>Trước khi bắt đầu</h2>
            <ul className={classes.checklist}>
              <li>
                <span aria-hidden="true" className={classes.checkIcon}>
                  <IconCheck size={14} strokeWidth={2.5} />
                </span>
                <span>Tiếng Việt là tiếng mẹ đẻ của bạn.</span>
              </li>
              <li>
                <span aria-hidden="true" className={classes.checkIcon}>
                  <IconCheck size={14} strokeWidth={2.5} />
                </span>
                <span>Đeo tai nghe và ngồi ở chỗ yên tĩnh, không dùng loa ngoài.</span>
              </li>
              <li>
                <span aria-hidden="true" className={classes.checkIcon}>
                  <IconCheck size={14} strokeWidth={2.5} />
                </span>
                <span>Cứ trả lời theo cảm nhận của bạn, không có đúng hay sai.</span>
              </li>
            </ul>
            <Button
              variant="subtle"
              size="md"
              className={classes.textBtn}
              rightSection={<IconChevronRight size={16} />}
              onClick={() => setGuideOpen(true)}
            >
              Xem trước các câu hỏi bạn sẽ trả lời
            </Button>
          </div>

          <div className={classes.col}>
            {resume ? (
              <div className={classes.panel} data-tone="info">
                <h2 className={classes.h2}>Bạn đang làm dở</h2>
                <p className={classes.small14}>
                  Lần trước, trên máy này, bạn{resume.raterName ? ` (biệt danh “${resume.raterName}”)` : ''} đã trả lời{' '}
                  {resume.rated}/{resume.total} câu.
                </p>
                <ProgressTicks
                  flags={resume.savedFlags}
                  current={resume.rated}
                  label="Phần đã làm lần trước"
                  valueText={`Đã trả lời ${resume.rated} trên ${resume.total} câu`}
                />
                <div className={classes.muted13}>
                  Còn {resume.total - resume.rated} câu, khoảng {minutesLeft(resume.total - resume.rated)} phút
                </div>
                <div className={classes.btnCol}>
                  <Button size="lg" fullWidth rightSection={<IconChevronRight size={18} />} onClick={onContinue}>
                    Làm tiếp từ câu {resume.rated + 1}
                  </Button>
                  <Button size="lg" variant="default" fullWidth onClick={onRestart}>
                    Bắt đầu lại từ đầu
                  </Button>
                </div>
                <p className={classes.note13}>
                  Câu trả lời cũ không hiện lại, để không ảnh hưởng cách bạn nghe các câu còn lại.
                </p>
              </div>
            ) : (
              <form
                className={classes.panel}
                onSubmit={(event) => {
                  event.preventDefault();
                  if (!creating && !nickTooLong) onStart(nick.trim());
                }}
              >
                {leftOldCount !== null ? (
                  <Notice tone="info" icon={<IconInfo size={18} />} className={classes.mt12}>
                    {leftOldCount} câu bạn trả lời lần trước vẫn được giữ và tính vào kết quả. Lần này bạn làm lại từ
                    câu 1.
                  </Notice>
                ) : null}
                <TextInput
                  className={leftOldCount !== null ? classes.mt16 : undefined}
                  label="Biệt danh (không bắt buộc)"
                  placeholder="Ví dụ: Mèo Mun"
                  autoComplete="off"
                  size="lg"
                  value={nick}
                  disabled={creating}
                  onChange={(event) => setNick(event.currentTarget.value)}
                  error={nickTooLong ? true : undefined}
                  aria-describedby="nick-help"
                />
                <div id="nick-help" className={classes.counterRow} data-error={nickTooLong || undefined}>
                  <span>
                    {nickTooLong
                      ? 'Biệt danh hơi dài, bạn rút gọn còn tối đa 40 ký tự nhé.'
                      : 'Chỉ để phân biệt các lượt trả lời. Nhóm không lưu tên thật hay email.'}
                  </span>
                  <span className="vd-num">
                    {nickCount}/{MOS_RATER_NAME_MAX}
                  </span>
                </div>
                {startError ? (
                  <Notice tone="danger" role="alert" title={startError.title} className={classes.mt12}>
                    {startError.text}
                  </Notice>
                ) : null}
                <div className={classes.mt16}>
                  <Button
                    type="submit"
                    size="lg"
                    fullWidth
                    disabled={nickTooLong || creating}
                    leftSection={creating ? <IconClock size={18} /> : undefined}
                    rightSection={creating ? undefined : <IconChevronRight size={18} />}
                    aria-describedby="start-note"
                  >
                    {creating ? 'Đang chuẩn bị…' : 'Bắt đầu'}
                  </Button>
                  <p
                    id="start-note"
                    className={`${classes.note13} ${classes.center} ${nickTooLong ? classes.errorText : ''}`}
                  >
                    {startNote}
                  </p>
                </div>
              </form>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
