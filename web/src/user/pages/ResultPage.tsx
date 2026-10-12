import { Button } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { latestOutput, outputsQuery, outputUrl } from '@/api/outputs';
import { jobQuery, segmentsQuery, speakersQuery } from '@/api/queries';
import { rerunEstimateQuery } from '@/api/segments';
import type { Segment } from '@/api/types';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconDownload, IconFilm } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { formatCredits, formatFileSize } from '@/shared/format';
import { useJobEvents } from '@/shared/hooks/useJobEvents';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { jobEntryPath, paths } from '@/shared/routes';

import {
  clock,
  segmentAt,
  sourceLang as sourceLangOf,
  speakerDirectory,
  speakerOf,
} from '../components/Editor/editorModel';
import editorClasses from '../components/Editor/Editor.module.css';
import {
  AudioSwitch,
  MediaFrame,
  MuteButton,
  PlayButton,
  SubtitlesButton,
  TimeCode,
  type AudioChoice,
  type SubtitleView,
} from '../components/Editor/MediaPanel';
import { IconBack, IconForward } from '../components/Editor/mediaIcons';
import type { MixerConfig } from '../components/Editor/trackMixer';
import { usePlayback } from '../components/Editor/usePlayback';
import { JobHeader } from '../components/JobHeader';
import { journeyProgress } from '../components/journey';
import { JourneyBar } from '../components/JourneyBar';
import { PageContainer } from '../components/PageContainer';
import { isRebuilding, resultView, staleBannerText, staleSegments } from '../components/Result/resultModel';
import classes from '../components/Result/Result.module.css';

/** Trang này không tắt tiếng theo track: trình trộn luôn tắt. */
const NO_MIXER: MixerConfig = {
  enabled: false,
  backgroundUrl: null,
  backgroundMuted: false,
  mutedSpeakers: new Set(),
  segmentsBySpeaker: new Map(),
  clipUrl: () => null,
  clipFollowsTimeline: false,
  muted: false,
};

const STEP_SECONDS = 5;

/**
 * /jobs/:jobId/result — Xem và tải về, bước 4 Hoàn thành (F26, F27, F13): xem video lồng tiếng có phụ đề song ngữ,
 * đổi giữa tiếng Việt và tiếng gốc mà vẫn giữ chỗ đang xem, tải MP4 của bản mới nhất; banner nhắc tạo lại khi có
 * câu sửa sau lúc tạo video (prototype Result.dc.html).
 */
export function ResultPage() {
  usePageTitle('Xem và tải về');
  const { jobId = '' } = useParams();
  const job = useQuery(jobQuery(jobId));
  const ready = job.isSuccess;
  // Luôn lấy lại danh sách file khi mở trang: vừa lồng xong thì bản mới nhất có thể chưa có trong cache.
  const outputs = useQuery({ ...outputsQuery(jobId), enabled: ready, refetchOnMount: 'always' });
  const segmentsQ = useQuery({ ...segmentsQuery(jobId), enabled: ready });
  const speakersQ = useQuery({ ...speakersQuery(jobId), enabled: ready });
  useJobEvents(jobId);

  const jobData = job.data;
  const stale = jobData?.status === 'completed' && (jobData.outputs_stale || outputs.data?.outputs_stale === true);
  const estimate = useQuery({ ...rerunEstimateQuery(jobId), enabled: stale });

  const segments = useMemo<readonly Segment[]>(() => segmentsQ.data?.items ?? [], [segmentsQ.data]);
  const directory = useMemo(() => speakerDirectory(speakersQ.data?.items ?? []), [speakersQ.data]);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const playback = usePlayback(videoRef, 0, NO_MIXER);
  const [audio, setAudio] = useState<AudioChoice>('vi');
  const [switchNote, setSwitchNote] = useState<string | null>(null);
  const [subsOn, setSubsOn] = useState(true);
  const [muted, setMuted] = useState(false);

  if (job.isError) {
    return (
      <PageContainer>
        <ErrorState error={job.error} onRetry={() => void job.refetch()} />
      </PageContainer>
    );
  }

  const header = (
    <JobHeader
      title={jobData?.title ?? ''}
      journey={<JourneyBar jobId={jobId} current="result" progress={journeyProgress(jobData)} />}
    />
  );

  const video = latestOutput(outputs.data, 'video');
  if (!jobData || outputs.isPending || (!video && outputs.isFetching)) {
    return (
      <>
        {header}
        <PageContainer>
          <LoadingState />
        </PageContainer>
      </>
    );
  }

  if (outputs.isError) {
    return (
      <>
        {header}
        <PageContainer>
          <ErrorState error={outputs.error} onRetry={() => void outputs.refetch()} />
        </PageContainer>
      </>
    );
  }

  if (resultView(video) === 'waiting' || !video) {
    const failed = jobData.status === 'failed' || jobData.status === 'cancelled';
    return (
      <>
        {header}
        <PageContainer>
          <EmptyState
            icon={<IconFilm size={24} />}
            title={failed ? 'Video chưa lồng tiếng xong' : 'Video đang được chuẩn bị'}
            description={
              failed
                ? 'Video dừng trước khi lồng tiếng xong. Bạn xem cách xử lý ở trang tiến độ nhé.'
                : 'Khi lồng tiếng xong, video hiện ở đây để bạn xem và tải về.'
            }
            actions={
              <Button component={Link} to={jobEntryPath(jobId, jobData.status)}>
                {jobData.status === 'awaiting_review'
                  ? 'Mở Duyệt phụ đề'
                  : jobData.status === 'awaiting_speakers'
                    ? 'Mở Thông tin nhân vật'
                    : 'Xem tiến độ'}
              </Button>
            }
          />
        </PageContainer>
      </>
    );
  }

  const { t, playing } = playback;
  const duration = jobData.input.duration ?? segments[segments.length - 1]?.end ?? 0;
  const lang = sourceLangOf(jobData);
  const isVi = audio === 'vi';
  const src = isVi ? video.url : outputUrl(jobId, 'source');
  const seg = segmentAt(segments, t);
  const subtitle: SubtitleView | null = seg
    ? {
        who: speakerOf(directory, seg.speaker).name,
        palette: speakerOf(directory, seg.speaker).palette,
        start: seg.start,
        orig: seg.text,
        origLang: lang,
        vi: seg.vi ?? '',
        viFirst: isVi,
      }
    : null;
  const rebuilding = isRebuilding(jobData, video);
  const staleList = staleSegments(segments);
  const cost = estimate.data
    ? estimate.data.free || estimate.data.credits === 0
      ? 'miễn phí'
      : `tốn ${formatCredits(estimate.data.credits)}`
    : null;

  const pickAudio = (next: AudioChoice) => {
    if (next === audio) return;
    setAudio(next);
    setSwitchNote(
      `Đã chuyển sang ${next === 'vi' ? 'tiếng Việt' : 'tiếng gốc'}. Video vẫn ở ${clock(t)}, đúng chỗ bạn đang xem.`,
    );
  };
  const nudge = (delta: number) => {
    setSwitchNote(null);
    playback.seek(Math.min(duration, Math.max(0, t + delta)));
  };

  return (
    <>
      {header}
      <PageContainer className={editorClasses.page}>
        {stale && !rebuilding ? (
          <Notice
            tone="warning"
            title="Video chưa có câu bạn vừa sửa"
            className={classes.banner}
            actions={
              <Button component={Link} to={paths.jobEditor(jobId)} variant="default">
                Xem câu đã sửa và tạo lại video
              </Button>
            }
          >
            {staleBannerText(staleList, cost)}
          </Notice>
        ) : null}
        {rebuilding ? (
          <Notice
            tone="info"
            title="Đang tạo lại video với các thay đổi"
            className={classes.banner}
            actions={
              <Button component={Link} to={paths.job(jobId)} variant="default">
                Xem tiến độ
              </Button>
            }
          >
            Bản hiện tại vẫn xem và tải được tới khi bản mới xong.
          </Notice>
        ) : null}
        <div className={classes.layout}>
          <section aria-labelledby="player-title" className={`${classes.card} ${classes.playerCard}`}>
            <h2 id="player-title" className={classes.cardTitle}>
              Xem video lồng tiếng
            </h2>
            <div className={editorClasses.player}>
              <MediaFrame
                videoRef={videoRef}
                src={src}
                unavailableText="Chưa phát được video này."
                tag={
                  <>
                    <span aria-hidden="true" className={editorClasses.langDot} data-vi={isVi} />
                    {isVi ? 'Tiếng Việt' : 'Tiếng gốc'}
                  </>
                }
                subtitle={subtitle}
                subtitlesOn={subsOn}
                muted={muted}
                onPlayingChange={playback.setPlaying}
                onTime={playback.onTime}
                onLoaded={playback.onLoaded}
              />
              <div className={editorClasses.transport} data-bordered="true">
                <PlayButton playing={playing} onToggle={playback.toggle} pauseLabel="Tạm dừng" />
                <button type="button" aria-label="Lùi 5 giây" className={editorClasses.stepBtn} onClick={() => nudge(-STEP_SECONDS)}>
                  <IconBack size={16} />5 giây
                </button>
                <button type="button" aria-label="Tua tới 5 giây" className={editorClasses.stepBtn} onClick={() => nudge(STEP_SECONDS)}>
                  5 giây
                  <IconForward size={16} />
                </button>
                <TimeCode t={t} duration={duration} />
                <label htmlFor="seek" className={classes.seekLabel}>
                  Vị trí trong video
                </label>
                <input
                  id="seek"
                  type="range"
                  min={0}
                  max={Math.max(1, Math.floor(duration))}
                  step={1}
                  value={Math.floor(t)}
                  aria-valuetext={`${clock(t)} trên ${clock(duration)}`}
                  className={editorClasses.seek}
                  onChange={(event) => {
                    setSwitchNote(null);
                    playback.seek(Number(event.currentTarget.value));
                  }}
                />
                <AudioSwitch value={audio} onChange={pickAudio} />
                <SubtitlesButton on={subsOn} onToggle={() => setSubsOn((v) => !v)} />
                <MuteButton muted={muted} onToggle={() => setMuted((m) => !m)} size="sm" />
              </div>
              <p role="status" className={classes.note} data-active={switchNote !== null}>
                {switchNote ?? 'Đổi giữa tiếng Việt và tiếng gốc vẫn giữ nguyên chỗ bạn đang xem.'}
              </p>
            </div>
          </section>
          <section aria-labelledby="dl-title" className={`${classes.card} ${classes.downloadCard}`}>
            <h2 id="dl-title" className={classes.cardTitle}>
              Tải về
            </h2>
            <div className={classes.file}>
              <div className={classes.fileHead}>
                <span aria-hidden="true" className={classes.fileIcon}>
                  <IconFilm size={22} />
                </span>
                <span className={classes.fileText}>
                  <span className={classes.fileTitle}>Video lồng tiếng Việt</span>
                  <span className={classes.fileMeta}>
                    {video.filename}
                    {video.size !== null ? ` · ${formatFileSize(video.size)}` : ''}
                  </span>
                  {stale ? <span className={classes.staleChip}>Chưa có câu vừa sửa</span> : null}
                </span>
              </div>
              <Button
                component="a"
                href={video.url}
                download={video.filename}
                variant="default"
                size="lg"
                fullWidth
                leftSection={<IconDownload size={18} />}
              >
                Tải video MP4
              </Button>
            </div>
          </section>
        </div>
      </PageContainer>
    </>
  );
}
