import { Button } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';

import { IconChevronRight, IconInfo, IconPlay } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { useNow } from '@/shared/hooks/useNow';

import classes from '../MosPage.module.css';

import { HeadphonesArt, IconVolume } from './mosIcons';
import { EAR_TEXT, TONE_HZ, TONE_SECONDS, toneSide, type Ear } from './mosLogic';

export interface HeadphoneStepProps {
  total: number;
  onContinue: () => void;
}

type AudioContextCtor = typeof AudioContext;

function audioContextCtor(): AudioContextCtor | null {
  const w = window as unknown as { AudioContext?: AudioContextCtor; webkitAudioContext?: AudioContextCtor };
  return w.AudioContext ?? w.webkitAudioContext ?? null;
}

/** Phát tiếng bíp 1 kHz dài 1,5 giây chỉ ở một bên tai (StereoPanner), có lên xuống âm lượng để không lách cách. */
function playTone(ctx: AudioContext, side: Ear, onEnd: () => void): void {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  const pan = ctx.createStereoPanner();
  osc.type = 'sine';
  osc.frequency.value = TONE_HZ;
  pan.pan.value = side === 'left' ? -1 : 1;
  const t0 = ctx.currentTime;
  gain.gain.setValueAtTime(0, t0);
  gain.gain.linearRampToValueAtTime(0.25, t0 + 0.03);
  gain.gain.setValueAtTime(0.25, t0 + TONE_SECONDS - 0.05);
  gain.gain.linearRampToValueAtTime(0, t0 + TONE_SECONDS);
  osc.connect(gain).connect(pan).connect(ctx.destination);
  osc.onended = onEnd;
  osc.start(t0);
  osc.stop(t0 + TONE_SECONDS);
}

/** Bước 2 "Kiểm tra tai nghe": phát tiếng bíp một bên tai, người nghe chọn đúng bên mới đi tiếp. */
export function HeadphoneStep({ total, onContinue }: HeadphoneStepProps) {
  const ctxRef = useRef<AudioContext | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [plays, setPlays] = useState(0);
  const [side, setSide] = useState<Ear | null>(null);
  const [toneStart, setToneStart] = useState<number | null>(null);
  const [ear, setEar] = useState<Ear | null>(null);
  const toneOn = toneStart !== null;
  const now = useNow(100, toneOn);

  useEffect(
    () => () => {
      if (timerRef.current) clearTimeout(timerRef.current);
      void ctxRef.current?.close().catch(() => undefined);
    },
    [],
  );

  const play = () => {
    if (toneOn) return;
    const next = toneSide(plays);
    setPlays(plays + 1);
    setSide(next);
    setEar(null);
    setToneStart(Date.now());
    const finish = () => {
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = null;
      setToneStart(null);
    };
    // Hẹn giờ dự phòng khi trình duyệt không phát được âm thanh.
    timerRef.current = setTimeout(finish, TONE_SECONDS * 1000 + 300);
    try {
      const Ctor = audioContextCtor();
      if (!Ctor) return;
      ctxRef.current ??= new Ctor();
      const ctx = ctxRef.current;
      if (ctx.state === 'suspended') void ctx.resume().catch(() => undefined);
      playTone(ctx, next, finish);
    } catch {
      // Không phát được (trình duyệt chặn âm thanh): hẹn giờ dự phòng vẫn mở lại nút.
    }
  };

  const answered = ear !== null;
  const checkOk = answered && ear === side;
  const checkWrong = answered && ear !== side;
  const earsLocked = plays === 0 || toneOn || checkWrong;
  const pct =
    toneStart === null ? (plays > 0 ? 100 : 0) : Math.min(100, ((now - toneStart) / (TONE_SECONDS * 1000)) * 100);
  const cup = (which: Ear): 'off' | 'soft' | 'on' => {
    if (answered) return side === which ? 'on' : 'off';
    return toneOn ? 'soft' : 'off';
  };

  let earDesc = 'Chọn một bên. Nếu chưa chắc, bạn bấm Phát lại.';
  if (plays === 0) earDesc = 'Bấm Phát tiếng bíp trước, rồi chọn bên bạn vừa nghe thấy.';
  else if (toneOn) earDesc = 'Đang phát, bạn nghe kỹ nhé.';
  else if (checkWrong) earDesc = 'Bấm Phát lại, nghe kỹ rồi chọn lại nhé.';
  let checkReason = 'Chọn đúng bên tai để tiếp tục.';
  if (checkOk) checkReason = `Tiếp theo: câu 1/${total}.`;
  else if (checkWrong) checkReason = 'Phát lại tiếng bíp và chọn đúng bên để tiếp tục.';

  return (
    <section aria-labelledby="check-title" className={classes.card}>
      <h1 id="check-title" className={classes.title}>
        Kiểm tra tai nghe
      </h1>
      <p className={classes.lead}>
        Đeo tai nghe, chỉnh âm lượng ở mức nghe thoải mái rồi giữ nguyên mức đó đến hết khảo sát. Tiếng bíp chỉ phát ở
        một bên tai.
      </p>

      <div className={`${classes.cols} ${classes.cols2} ${classes.mt16}`}>
        <div className={classes.col}>
          <div className={classes.toneBox}>
            <HeadphonesArt left={cup('left')} right={cup('right')} waves={toneOn} />
            <div className={classes.toneControls}>
              <Button
                size="lg"
                fullWidth
                disabled={toneOn}
                leftSection={toneOn ? <IconVolume /> : <IconPlay size={20} />}
                onClick={play}
              >
                {toneOn ? 'Đang phát…' : plays === 0 ? 'Phát tiếng bíp' : 'Phát lại'}
              </Button>
              <div
                role="progressbar"
                aria-label="Tiếng bíp thử"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(pct)}
                className={classes.toneBar}
              >
                <div className={classes.toneFill} style={{ width: `${pct}%` }} />
              </div>
              <div className={classes.progressFoot}>
                <span>Tiếng bíp dài 1,5 giây</span>
                <span>{plays === 0 ? 'Chưa phát lần nào' : `Đã phát ${plays} lần`}</span>
              </div>
            </div>
          </div>
        </div>

        <div className={classes.col}>
          <h2 id="ear-title" className={classes.h2}>
            Bạn nghe tiếng bíp ở bên nào?
          </h2>
          <p id="ear-desc" className={classes.muted14}>
            {earDesc}
          </p>
          <div role="group" aria-labelledby="ear-title" aria-describedby="ear-desc" className={classes.ears}>
            {(
              [
                ['left', 'Trái', 'Tai trái'],
                ['right', 'Phải', 'Tai phải'],
              ] as const
            ).map(([key, label, sub]) => (
              <button
                key={key}
                type="button"
                className={classes.ear}
                aria-pressed={ear === key}
                data-wrong={checkWrong && ear === key ? true : undefined}
                disabled={earsLocked && ear !== key}
                onClick={() => {
                  if (!earsLocked) setEar(key);
                }}
              >
                <span aria-hidden="true" className={classes.earDot} />
                <span>
                  <span className={classes.earLabel}>{label}</span>
                  <span className={classes.muted13}>{sub}</span>
                </span>
              </button>
            ))}
          </div>

          {checkOk ? (
            <Notice tone="success" title={`Đúng rồi, tiếng bíp phát ở ${EAR_TEXT[side]}`} className={classes.mt16}>
              Tai nghe đã đeo đúng chiều. Bạn có thể bắt đầu nghe.
            </Notice>
          ) : null}
          {checkWrong && side !== null ? (
            <Notice tone="warning" title={`Chưa khớp: tiếng bíp phát ở ${EAR_TEXT[side]}`} className={classes.mt16}>
              Bạn chọn {EAR_TEXT[ear]}. Có thể tai nghe đang đeo ngược, hoặc máy đang phát cùng một tiếng ra cả hai bên.
              Bạn kiểm tra lại rồi bấm Phát lại, lần sau tiếng bíp có thể ở bên kia.
            </Notice>
          ) : null}

          <div className={classes.checkFoot}>
            <Button
              size="lg"
              fullWidth
              disabled={!checkOk}
              rightSection={<IconChevronRight size={18} />}
              aria-describedby="check-reason"
              onClick={onContinue}
            >
              Bắt đầu nghe
            </Button>
            <p id="check-reason" className={`${classes.note13} ${classes.center}`}>
              {checkReason}
            </p>
          </div>

          <p className={classes.hint}>
            <IconInfo size={16} />
            <span>
              Không nghe thấy gì? Bạn kiểm tra tai nghe đã cắm chặt chưa và máy có đang tắt tiếng không, rồi phát lại.
            </span>
          </p>
        </div>
      </div>
    </section>
  );
}
