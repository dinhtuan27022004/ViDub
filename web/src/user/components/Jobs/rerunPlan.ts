/**
 * Kế hoạch của hộp "Lồng lại" (prototype Jobs.dc.html, dialogVals kind 'rerun'): làm tiếp từ bước nào, phần nào
 * được giữ, có cần chọn lại ngôn ngữ hay đổi sang bộ giọng mặc định, và câu chi phí theo báo giá của máy chủ.
 */
import type { CreditEstimate, RerunBody } from '@/api/jobs';
import type { Job } from '@/api/types';
import { formatCredits } from '@/shared/format';

import { stageErrorText } from './jobMessages';
import {
  USER_STEPS,
  VOICE_SET_LABELS,
  costSentence,
  firstUnfinishedStage,
  keptStepLabels,
  userStepOf,
  voiceSetLabel,
} from './jobPresentation';

export interface RerunPlan {
  body: RerunBody;
  description: string;
  kept: string | null;
  note: { tone: 'warning'; text: string } | null;
  confirmLabel: string;
  needLang: boolean;
  /** Lồng lại bằng bộ giọng mặc định thay cho bộ giọng vừa gặp sự cố: có thêm "Chọn đoạn mẫu khác". */
  voiceRetry: boolean;
  ttsAdapter: string | null;
}

/** Cách lồng lại theo chỗ video dừng và lỗi lần trước (prototype dialogVals kind 'rerun'). */
export function planRerun(job: Job, defaultTtsAdapter: string | null): RerunPlan {
  const from = firstUnfinishedStage(job);
  const step = userStepOf(from);
  const kept = keptStepLabels(from);
  const plan: RerunPlan = {
    body: { from_stage: null },
    description:
      step.n === 1 && !job.stages.some((s) => s.status === 'done')
        ? `Hệ thống làm lại video này từ đầu, bắt đầu từ bước “${USER_STEPS[0]?.label ?? ''}”.`
        : `Hệ thống làm tiếp từ bước “${step.label}”.`,
    kept: kept.length > 0 ? `Phần đã xong được giữ lại nên lần này nhanh hơn: ${kept.join(', ')}.` : null,
    note: null,
    confirmLabel: 'Lồng lại',
    needLang: false,
    voiceRetry: false,
    ttsAdapter: null,
  };
  const error = job.status === 'failed' ? job.error : null;
  if (error?.code === 'LANGUAGE_NOT_SUPPORTED') {
    plan.needLang = true;
    plan.note = {
      tone: 'warning',
      text: `${stageErrorText(error).title}. Nếu video thật ra nói tiếng Anh hoặc tiếng Trung, bạn chọn đúng ngôn ngữ rồi lồng lại.`,
    };
  }
  const current = job.options.tts.adapter;
  if (
    error?.code === 'TTS_FAILED' &&
    defaultTtsAdapter &&
    current !== defaultTtsAdapter &&
    VOICE_SET_LABELS[defaultTtsAdapter]
  ) {
    const defaultLabel = voiceSetLabel(defaultTtsAdapter) ?? '';
    const refText = error.details.adapter_code === 'REF_TEXT_REQUIRED';
    plan.voiceRetry = true;
    plan.ttsAdapter = defaultTtsAdapter;
    plan.body = { from_stage: 'tts', options: { tts: { adapter: defaultTtsAdapter } } };
    plan.confirmLabel = `Lồng lại bằng “${defaultLabel}”`;
    plan.note = {
      tone: 'warning',
      text: refText
        ? `Lần trước giọng nhanh chưa dùng được vì đoạn giọng mẫu của một nhân vật chưa rõ lời. Lần này hệ thống dùng “${defaultLabel}” (khuyên dùng).`
        : `Lần trước chưa lồng được giọng${
            voiceSetLabel(current) ? ` bằng “${voiceSetLabel(current) ?? ''}”` : ''
          }. Lần này hệ thống dùng “${defaultLabel}” (khuyên dùng).`,
    };
  }
  return plan;
}

/** Câu chi phí của hộp Lồng lại theo báo giá của máy chủ. */
export function rerunCreditText(estimate: CreditEstimate): string {
  if (estimate.kind === 'reuse_hold') return 'Miễn phí, credit đang giữ tạm vẫn dành cho video này.';
  if (estimate.free || estimate.credits === 0) return 'Lần này miễn phí.';
  return `${costSentence(estimate.credits, estimate.duration, estimate.minutes)} Credit được giữ tạm, chỉ bị trừ khi video lồng xong. Số dư sau khi lồng: ${formatCredits(estimate.balance_after)}.`;
}
