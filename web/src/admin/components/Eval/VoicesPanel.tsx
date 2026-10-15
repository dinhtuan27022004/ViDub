import { Button, TextInput } from '@mantine/core';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { deleteMosResponse, normalizeResponseCode, type MosSet } from '@/api/adminEval';
import { qk } from '@/api/queryKeys';
import { ConfirmDialog } from '@/shared/components/ConfirmDialog';
import { IconTrash } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError, type FriendlyError } from '@/shared/errors';

import { TechDetails } from '../TechDetails';

import { Badge } from './Badge';
import classes from './Eval.module.css';
import { BADGE_LABEL, voiceInfo } from './evalModel';

const DELETE_ERRORS: Record<string, FriendlyError> = {
  MOS_SESSION_NOT_FOUND: {
    title: 'Không tìm thấy lượt trả lời này',
    text: 'Không có lượt trả lời nào ứng với mã này, hoặc lượt đó đã được xoá rồi. Bạn kiểm tra lại mã người nghe gửi nhé.',
  },
  VALIDATION_ERROR: {
    title: 'Mã chưa đúng dạng',
    text: 'Mã gồm 8 chữ hoặc số, ví dụ 5Q8W-2E3R.',
  },
};

/** Tab Giọng và người nghe: các giọng trong khảo sát, dữ liệu người tham gia, xoá một lượt trả lời theo mã. */
export function VoicesPanel({ set }: { set: MosSet }) {
  const voices = set.systems.map(voiceInfo);
  const hasRef = voices.some((v) => v.ref);
  return (
    <div className={classes.row}>
      <section aria-labelledby="voices-title" className={`${classes.card} ${classes.fade}`}>
        <h2 id="voices-title" className={classes.h2Big}>
          Các giọng trong khảo sát
        </h2>
        <p className={classes.sub}>
          {hasRef
            ? `${voices.length} giọng, gồm một bản đọc của người thật để làm mốc. Người nghe không biết đoạn nào là giọng nào.`
            : `${voices.length} giọng lồng tiếng tự động. Người nghe không biết đoạn nào là giọng nào.`}
        </p>
        <ol className={`${classes.list} ${classes.voices}`}>
          {voices.map((v, i) => (
            <li
              key={v.key}
              className={`${classes.voice} ${classes.fade}`}
              style={{ animationDelay: `calc(var(--vd-motion-k) * ${60 + i * 50}ms)` }}
            >
              <span aria-hidden="true" className={classes.voiceNo}>
                {i + 1}
              </span>
              <span className={classes.voiceText}>
                <span className={classes.voiceTitle}>
                  <span>{v.name}</span>
                  {v.badges.map((b) => (
                    <Badge key={b} tone={BADGE_LABEL[b].tone}>
                      {BADGE_LABEL[b].label}
                    </Badge>
                  ))}
                </span>
                <span className={classes.muted}>{v.desc}</span>
              </span>
            </li>
          ))}
        </ol>
        <TechDetails
          lines={[
            ...voices.map((v, i) => `${i + 1}. ${v.key}`),
            'Khoá <adapter>_m<mức>, dùng chung với benchmark và trang So sánh giọng đọc',
          ]}
        />
      </section>
      <ParticipantData />
    </div>
  );
}

function ParticipantData() {
  const queryClient = useQueryClient();
  const [raw, setRaw] = useState('');
  const [code, setCode] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const remove = useMutation({
    mutationFn: (c: string) => deleteMosResponse(c),
    onSuccess: async (_data, c) => {
      setCode(null);
      setRaw('');
      setDone(c);
      await queryClient.invalidateQueries({ queryKey: qk.admin.eval.sets().slice(0, 2) });
    },
  });

  const ask = () => {
    const normalized = normalizeResponseCode(raw);
    setDone(null);
    remove.reset();
    if (!normalized) {
      setFieldError('Mã gồm 8 chữ hoặc số, ví dụ 5Q8W-2E3R.');
      return;
    }
    setFieldError(null);
    setCode(normalized);
  };
  const error = remove.error ? friendlyError(remove.error, DELETE_ERRORS) : null;

  return (
    <section
      aria-labelledby="privacy-title"
      className={`${classes.card} ${classes.fade}`}
      style={{ animationDelay: 'calc(var(--vd-motion-k) * 90ms)' }}
    >
      <h2 id="privacy-title" className={classes.h2}>
        Dữ liệu người tham gia
      </h2>
      <p className={classes.sub}>Chỉ lưu biệt danh người nghe tự nhập. Không lưu tên thật hay email.</p>
      <p className={classes.sub}>
        Cuối khảo sát, mỗi người nghe nhận một mã lượt trả lời, ví dụ 5Q8W-2E3R. Khi có người muốn rút lại câu trả lời,
        họ gửi mã này cho bạn. Bạn nhập mã vào ô dưới đây, toàn bộ điểm của lượt đó sẽ được bỏ khỏi kết quả.
      </p>
      <form
        className={classes.deleteForm}
        onSubmit={(e) => {
          e.preventDefault();
          ask();
        }}
      >
        <TextInput
          className={classes.field}
          size="lg"
          label="Mã lượt trả lời"
          placeholder="Ví dụ: 5Q8W-2E3R"
          autoComplete="off"
          value={raw}
          error={fieldError ?? undefined}
          onChange={(e) => {
            setRaw(e.currentTarget.value);
            setFieldError(null);
          }}
        />
        <Button
          type="submit"
          variant="outline"
          color="red"
          className={`${classes.deleteButton} ${classes.btnStrong}`}
          leftSection={<IconTrash size={18} />}
          disabled={code !== null}
        >
          Xoá lượt trả lời
        </Button>
      </form>
      <ConfirmDialog
        opened={code !== null}
        className={classes.gapTop}
        icon="trash"
        headingLevel={3}
        title={`Xoá lượt trả lời ${code ?? ''}?`}
        description="Toàn bộ điểm và nhận xét của lượt này bị bỏ khỏi kết quả, kết quả và file CSV tính lại ngay. Bạn không thể hoàn tác."
        cancelLabel="Giữ nguyên"
        confirmLabel="Xoá lượt trả lời"
        loading={remove.isPending}
        onCancel={() => {
          setCode(null);
          remove.reset();
        }}
        onConfirm={() => code && remove.mutate(code)}
      >
        {error ? (
          <Notice tone="danger" role="alert" title={error.title}>
            {error.text}
          </Notice>
        ) : null}
      </ConfirmDialog>
      {done ? (
        <Notice tone="success" className={`${classes.gapTop} ${classes.pop}`}>
          Đã xoá lượt trả lời {done}. Kết quả đã tính lại không có lượt này.
        </Notice>
      ) : null}
      <TechDetails
        lines={[
          'Mã 5Q8W-2E3R = session_id mos_5q8w2e3r',
          'DELETE /api/v1/admin/eval/mos/responses/{response_code} · mos_ratings xoá theo CASCADE',
          'python -m app.eval.delete_session <session_id> vẫn dùng được khi không có web',
        ]}
      />
    </section>
  );
}
