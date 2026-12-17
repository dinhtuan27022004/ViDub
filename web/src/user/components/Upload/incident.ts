/**
 * Thẻ sự cố của trang Tiến độ (F06, F45, luồng 5; prototype JobProgress.dc.html): đổi lỗi của khâu thành tiêu đề,
 * lý do, số credit được hoàn, vị trí dừng và phần được giữ; chọn nút chính và các bộ giọng để lồng lại.
 * Không trả về mã lỗi hay tên adapter.
 */
import type { RerunBody, TtsAdapterCapability } from '@/api/jobs';
import type { Job, Segment, Speaker } from '@/api/types';
import { formatCredits } from '@/shared/format';

import { stageErrorText } from '../Jobs/jobMessages';
import {
  TEAM_VOICE_ADAPTER,
  firstUnfinishedStage,
  keptStepLabels,
  refundedCredits,
  voiceSetLabel,
} from '../Jobs/jobPresentation';

export interface VoiceChoice {
  value: string;
  label: string;
  disabled: boolean;
}

export interface IncidentView {
  title: string;
  /** Lý do kèm câu hoàn credit. */
  reason: string;
  /** Vị trí dừng: thời điểm câu (m:ss) và tên nhân vật; null khi không biết. */
  where: { time: number; speaker: string } | null;
  /** Phần được giữ khi lồng lại. */
  kept: string | null;
  /** Lỗi ở bước lồng giọng: có "Chọn đoạn mẫu khác" và "Lồng lại bằng giọng khác". */
  voiceProblem: boolean;
  /** Nhân vật gặp sự cố (mở Thông tin nhân vật đúng nhân vật đó). */
  speakerId: string | null;
  /** Video nói ngôn ngữ chưa hỗ trợ: phải chọn lại ngôn ngữ trước khi lồng lại. */
  needLang: boolean;
  primaryLabel: string;
  primaryBody: RerunBody;
  /** Adapter TTS mà nút chính dùng (để báo giá); null khi giữ nguyên. */
  primaryAdapter: string | null;
  /** Các bộ giọng khác cho "Lồng lại bằng giọng khác". */
  altVoices: VoiceChoice[];
}

export interface IncidentContext {
  /** Adapter TTS mặc định (capabilities.tts.engine). */
  defaultAdapter: string | null;
  ttsAdapters: readonly TtsAdapterCapability[];
  segment: Segment | null;
  speakers: readonly Speaker[];
}

/** Bộ giọng cho "Lồng lại bằng giọng khác": mọi bộ giọng tiếng Việt trừ bộ của nút chính. */
export function alternativeVoices(
  adapters: readonly TtsAdapterCapability[],
  current: string,
  primary: string | null,
): VoiceChoice[] {
  const out: VoiceChoice[] = [];
  for (const adapter of adapters) {
    const label = voiceSetLabel(adapter.name);
    if (!label || !adapter.languages.includes('vi') || adapter.name === primary) continue;
    const notes: string[] = [];
    if (adapter.name === current) notes.push('vừa gặp sự cố');
    if (!adapter.available) notes.push('sắp có');
    out.push({
      value: adapter.name,
      label: notes.length > 0 ? `${label} (${notes.join(', ')})` : label,
      disabled: !adapter.available,
    });
  }
  if (!out.some((v) => v.value === TEAM_VOICE_ADAPTER) && primary !== TEAM_VOICE_ADAPTER) {
    out.push({ value: TEAM_VOICE_ADAPTER, label: `${voiceSetLabel(TEAM_VOICE_ADAPTER) ?? ''} (sắp có)`, disabled: true });
  }
  // Bộ giọng dùng được lên trước, bộ vừa gặp sự cố sau cùng trong nhóm dùng được.
  return out.sort((a, b) => Number(a.disabled) - Number(b.disabled) || Number(a.value === current) - Number(b.value === current));
}

export function incidentView(job: Job, ctx: IncidentContext): IncidentView {
  const error = job.error;
  const failedStage = job.stages.find((s) => s.status === 'failed')?.name ?? firstUnfinishedStage(job);
  const friendly = stageErrorText(error);
  const refunded = refundedCredits(job.billing);
  const refundText = refunded > 0 ? ` Bạn không mất credit: ${formatCredits(refunded)} đã được hoàn lại vào tài khoản.` : '';
  const voiceProblem = error?.code === 'TTS_FAILED' || failedStage === 'tts';

  const speakerId = ctx.segment?.speaker ?? null;
  const speaker = speakerId ? ctx.speakers.find((s) => s.id === speakerId) : undefined;
  const speakerName = speaker?.name ?? null;

  let title = friendly.title;
  let reason = friendly.text;
  if (error?.code === 'TTS_FAILED') {
    if (speakerName) title = `Chưa lồng được giọng cho ${speakerName}`;
    if (error.details.adapter_code === 'REF_TEXT_REQUIRED') {
      reason = 'Đoạn giọng mẫu của nhân vật này chưa rõ lời nên giọng nhanh không dùng được.';
    } else if (speakerName) {
      reason = 'Hệ thống chưa tạo được giọng tiếng Việt cho một câu của nhân vật này.';
    }
  }

  let kept: string | null;
  if (failedStage === 'tts' || failedStage === 'mix') {
    kept = 'Phân tích âm thanh và phụ đề bạn đã duyệt vẫn được giữ, nên lồng lại nhanh hơn.';
  } else {
    const steps = keptStepLabels(failedStage);
    kept = steps.length > 0 ? `${steps.join(', ')} vẫn được giữ, nên lồng lại nhanh hơn.` : null;
  }

  const current = job.options.tts.adapter;
  const defaultAdapter = ctx.defaultAdapter;
  const switchToDefault =
    voiceProblem && defaultAdapter !== null && current !== defaultAdapter && voiceSetLabel(defaultAdapter) !== null;
  const needLang = error?.code === 'LANGUAGE_NOT_SUPPORTED';
  const primaryAdapter = switchToDefault ? defaultAdapter : null;

  return {
    title,
    reason: `${reason}${refundText}`,
    where: ctx.segment && speakerName ? { time: ctx.segment.start, speaker: speakerName } : null,
    kept,
    voiceProblem,
    speakerId,
    needLang,
    primaryLabel: switchToDefault ? `Lồng lại bằng “${voiceSetLabel(defaultAdapter) ?? ''}”` : 'Lồng lại',
    primaryBody: switchToDefault ? { from_stage: 'tts', options: { tts: { adapter: defaultAdapter } } } : { from_stage: null },
    primaryAdapter,
    altVoices: voiceProblem ? alternativeVoices(ctx.ttsAdapters, current, switchToDefault ? defaultAdapter : current) : [],
  };
}

/** Câu giải thích dưới ô "Giọng lồng tiếng" của "Lồng lại bằng giọng khác". */
export function altVoiceHelp(choice: string, current: string, speakerName: string | null, credits: number | null): string {
  const cost = credits === null ? '' : credits > 0 ? ` Giữ tạm ${formatCredits(credits)} như lần đầu.` : ' Lần này miễn phí.';
  if (choice === current) {
    return `Đoạn giọng mẫu của ${speakerName ?? 'nhân vật này'} vẫn chưa rõ lời. Bạn nên chọn đoạn mẫu khác trước, nếu không có thể gặp lại sự cố.`;
  }
  if (choice === 'mms_tts_vie') return `Một giọng chung cho mọi nhân vật, không giữ chất giọng.${cost}`;
  return `Hệ thống lồng lại mọi câu bằng “${voiceSetLabel(choice) ?? ''}”, phụ đề bạn đã duyệt được giữ nguyên.${cost}`;
}
