import { Button, TextInput } from '@mantine/core';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { hasErrorCode } from '@/api/client';
import { qk } from '@/api/queryKeys';
import { saveSpeakerAsVoice, type Voice } from '@/api/speakers';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { paths } from '@/shared/routes';

import classes from './Speakers.module.css';

/** Tên giọng tối đa 60 ký tự (save-as-voice). */
const VOICE_NAME_MAX = 60;

export interface SaveAsVoiceProps {
  jobId: string;
  jobTitle: string;
  speakerId: string;
  name: string;
  /** Giọng đã lưu từ nhân vật này (tìm trong thư viện theo source.speaker_id). */
  savedVoice: Voice | null;
  disabled: boolean;
}

/** Biểu tượng dấu trang của nút "Lưu vào Giọng đọc". */
function IconBookmark() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M6 3h12v18l-6-4-6 4z" />
    </svg>
  );
}

/**
 * "Lưu vào Giọng đọc" (F23): lưu đoạn mẫu của nhân vật thành một giọng trong thư viện để dùng lại cho video khác
 * (POST save-as-voice). Máy chủ tự ghi ghi chú quyền dùng giọng vì mẫu cắt từ video của chính người dùng.
 */
export function SaveAsVoice({ jobId, jobTitle, speakerId, name, savedVoice, disabled }: SaveAsVoiceProps) {
  const client = useQueryClient();
  const [voiceName, setVoiceName] = useState<string | null>(null);
  const [nameError, setNameError] = useState(false);
  const value = voiceName ?? `${name} (${jobTitle})`.slice(0, VOICE_NAME_MAX);
  const inputId = `luu-ten-${speakerId}`;

  const save = useMutation({
    mutationFn: (voice: string) => saveSpeakerAsVoice(jobId, speakerId, voice),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: qk.voices.all() });
    },
  });
  const saved = save.data ?? savedVoice;

  if (saved) {
    return (
      <div className={classes.stack}>
        <h3 className={classes.h3}>Lưu vào Giọng đọc</h3>
        <Notice tone="success" title="Đã lưu vào Giọng đọc">
          Giọng này đã có trong Giọng đọc với tên “{saved.name}”. Bạn chọn được nó cho nhân vật ở mọi video.{' '}
          <Link to={paths.voices}>Mở Giọng đọc</Link>
        </Notice>
      </div>
    );
  }

  const errorText = save.error
    ? hasErrorCode(save.error, 'VOICE_SAMPLE_INVALID')
      ? 'Đoạn mẫu của nhân vật ngắn hơn 5 giây nên chưa lưu thành giọng được. Bạn chọn đoạn mẫu dài hơn ở mục Câu thoại trước nhé.'
      : friendlyError(save.error).text
    : null;

  return (
    <div className={classes.stack}>
      <h3 className={classes.h3}>Lưu vào Giọng đọc</h3>
      <p className={classes.caption}>Dùng lại giọng này cho video khác.</p>
      <form
        className={classes.formStack}
        onSubmit={(e) => {
          e.preventDefault();
          const trimmed = value.trim();
          if (!trimmed) {
            setNameError(true);
            return;
          }
          save.mutate(trimmed);
        }}
      >
        <TextInput
          id={inputId}
          label="Tên giọng"
          size="lg"
          classNames={{ label: classes.label }}
          value={value}
          maxLength={VOICE_NAME_MAX}
          onChange={(e) => {
            setVoiceName(e.currentTarget.value);
            setNameError(false);
          }}
          error={nameError ? 'Bạn đặt tên cho giọng nhé.' : undefined}
          description={nameError ? undefined : 'Tên này hiện khi bạn chọn giọng cho nhân vật.'}
          inputWrapperOrder={['label', 'input', 'description', 'error']}
          disabled={disabled}
        />
        <Button
          type="submit"
          variant="default"
          loading={save.isPending}
          disabled={disabled}
          leftSection={<IconBookmark />}
        >
          Lưu vào Giọng đọc
        </Button>
      </form>
      {errorText ? (
        <Notice tone="danger" role="alert" title="Chưa lưu được giọng">
          {errorText}
        </Notice>
      ) : null}
    </div>
  );
}
