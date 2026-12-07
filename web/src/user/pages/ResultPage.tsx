import { Button } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { latestOutput, outputsQuery, playbackUrl } from '@/api/outputs';
import { jobQuery, segmentsQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import { rerunChangedSegments, rerunEstimateQuery } from '@/api/segments';
import type { Job, Segment } from '@/api/types';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconFilm, IconSettings } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatCredits } from '@/shared/format';
import { useJobEvents } from '@/shared/hooks/useJobEvents';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { jobEntryPath, paths } from '@/shared/routes';

import {
  clock,
  reviewSummary,
  segmentAt,
  sourceLang as sourceLangOf,
  sourceLangLabel,
} from '../components/Editor/editorModel';
import type { MixerConfig } from '../components/Editor/trackMixer';
import { usePlayback } from '../components/Editor/usePlayback';
import { JobHeader } from '../components/JobHeader';
import { PageContainer } from '../components/PageContainer';
import { isRebuilding, resultView, staleBannerText, staleSegments } from '../components/Result/resultModel';
import classes from '../components/Result/Result.module.css';
import { DownloadCard, ResultHero, ResultSkeleton, type ResultMedal } from '../components/Result/ResultParts';
import {
  ResultPlayer,
  type AudioChoice,
  type ResultSubtitle,
  type SwitchNote,
} from '../components/Result/ResultPlayer';
import { EDITOR_REVIEW_PARAM, VideoSettings } from '../components/Result/VideoSettings';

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

/**
 * /jobs/:jobId/result — trang video (F26, F27, F13): xem video lồng tiếng có phụ đề song ngữ trên trình phát kiểu
 * YouTube, đổi giữa tiếng Việt và tiếng gốc mà vẫn giữ chỗ đang xem, tải MP4 của bản mới nhất (ResultGold.dc.html).
 * Lồng tiếng trước, sửa sau (docs/adr/1010): nút "Cài đặt" mở ngăn kéo gom mọi chức năng chỉnh sửa; banner nhắc tạo
 * lại khi có câu sửa sau lúc tạo video, bấm là tạo lại ngay.
 */
export function ResultPage() {
  usePageTitle('Xem và tải về');
  const { jobId = '' } = useParams();
  const job = useQuery(jobQuery(jobId));
  const ready = job.isSuccess;
  // Luôn lấy lại danh sách file khi mở trang: vừa lồng xong thì bản mới nhất có thể chưa có trong cache.
  const outputs = useQuery({ ...outputsQuery(jobId), enabled: ready, refetchOnMount: 'always' });
  const segmentsQ = useQuery({ ...segmentsQuery(jobId), enabled: ready });
  useJobEvents(jobId);

  const jobData = job.data;
  const stale = jobData?.status === 'completed' && (jobData.outputs_stale || outputs.data?.outputs_stale === true);
  const estimate = useQuery({ ...rerunEstimateQuery(jobId), enabled: stale });

  const segments = useMemo<readonly Segment[]>(() => segmentsQ.data?.items ?? [], [segmentsQ.data]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const client = useQueryClient();
  const rebuild = useMutation({
    mutationFn: () => rerunChangedSegments(jobId, estimate.data ? estimate.data.credits : null),
    onSuccess: () => {
      setSettingsOpen(false);
      client.setQueryData<Job>(qk.jobs.detail(jobId), (old) =>
        old ? { ...old, status: 'queued', current_stage: null } : old,
      );
      void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId), exact: true });
      void client.invalidateQueries({ queryKey: qk.jobs.lists() });
      void client.invalidateQueries({ queryKey: qk.credits.all() });
    },
  });

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const playback = usePlayback(videoRef, 0, NO_MIXER);
  const [audio, setAudio] = useState<AudioChoice>('vi');
  const [note, setNote] = useState<SwitchNote | null>(null);
  const [subsOn, setSubsOn] = useState(true);
  const [muted, setMuted] = useState(false);

  if (job.isError) {
    return (
      <PageContainer>
        <ErrorState error={job.error} onRetry={() => void job.refetch()} />
      </PageContainer>
    );
  }

  const video = latestOutput(outputs.data, 'video');
  const loading = !jobData || outputs.isPending || (!video && outputs.isFetching);
  const failedJob = jobData?.status === 'failed' || jobData?.status === 'cancelled';
  const rebuilding = jobData ? isRebuilding(jobData, video) : false;
  const duration = jobData?.input.duration ?? segments[segments.length - 1]?.end ?? 0;
  const lang = sourceLangOf(jobData);

  let medal: ResultMedal = 'neutral';
  if (!loading && !outputs.isError && video && !rebuilding) medal = 'done';
  else if (!loading && !video && failedJob) medal = 'failed';

  const langLine = jobData
    ? `${sourceLangLabel(lang)} → Tiếng Việt${jobData.input.duration ? ` · ${clock(jobData.input.duration)}` : ''}`
    : null;

  const canSettle = Boolean(jobData) && medal !== 'failed' && Boolean(video);
  const header = (
    <JobHeader
      title={jobData?.title ?? ''}
      journey={
        <div className={classes.heroRow}>
          <ResultHero medal={medal} langLine={langLine} />
          {canSettle ? (
            <div className={classes.heroActions}>
              <Button
                variant="default"
                size="md"
                leftSection={<IconSettings size={20} />}
                onClick={() => setSettingsOpen(true)}
              >
                Cài đặt
              </Button>
            </div>
          ) : null}
        </div>
      }
    />
  );

  if (loading) {
    return (
      <>
        {header}
        <PageContainer className={classes.main}>
          <ResultSkeleton />
        </PageContainer>
      </>
    );
  }

  if (outputs.isError) {
    return (
      <>
        {header}
        <PageContainer className={classes.main}>
          <ErrorState error={outputs.error} onRetry={() => void outputs.refetch()} />
        </PageContainer>
      </>
    );
  }

  if (resultView(video) === 'waiting' || !video) {
    return (
      <>
        {header}
        <PageContainer className={classes.main}>
          <EmptyState
            icon={<IconFilm size={24} />}
            title={failedJob ? 'Video chưa lồng tiếng xong' : 'Video đang được chuẩn bị'}
            description={
              failedJob
                ? 'Video dừng trước khi lồng tiếng xong. Bạn xem cách xử lý ở trang tiến độ nhé.'
                : 'Khi lồng tiếng xong, video hiện ở đây để bạn xem và tải về.'
            }
            actions={
              <Button component={Link} to={jobEntryPath(jobId, jobData.status)}>
                {jobData.status === 'awaiting_review' ? 'Mở Duyệt phụ đề' : 'Xem tiến độ'}
              </Button>
            }
          />
        </PageContainer>
      </>
    );
  }

  const { t } = playback;
  const isVi = audio === 'vi';
  // Xem bằng bản xem trước 480p khi đã có (nhẹ cho đường truyền chậm); nút tải về vẫn là video đầy đủ.
  const src = isVi ? (playbackUrl(outputs.data, jobId, 'video') ?? video.url) : playbackUrl(outputs.data, jobId, 'source');
  const seg = segmentAt(segments, t);
  const subtitle: ResultSubtitle | null = seg
    ? { key: seg.id, orig: seg.text, origLang: lang, vi: seg.vi ?? '', viFirst: isVi }
    : null;
  const staleList = staleSegments(segments);
  const review = reviewSummary(segments);
  const cost = estimate.data
    ? estimate.data.free || estimate.data.credits === 0
      ? 'miễn phí'
      : `tốn ${formatCredits(estimate.data.credits)}`
    : null;

  const pickAudio = (next: AudioChoice) => {
    if (next === audio) return;
    setAudio(next);
    setNote((old) => ({
      text: `Đã chuyển sang ${next === 'vi' ? 'tiếng Việt' : 'tiếng gốc'}. Video vẫn ở ${clock(t)}, đúng chỗ bạn đang xem.`,
      n: (old?.n ?? -1) + 1,
    }));
  };
  const seek = (time: number) => {
    setNote(null);
    playback.seek(Math.min(duration, Math.max(0, time)));
  };

  return (
    <>
      {header}
      <PageContainer className={classes.main}>
        {stale && !rebuilding ? (
          <Notice
            tone="warning"
            title="Video chưa có câu bạn vừa sửa"
            className="vd-fade-up"
            actions={
              <>
                <Button onClick={() => rebuild.mutate()} loading={rebuild.isPending}>
                  Tạo lại video
                </Button>
                <Button component={Link} to={paths.jobEditor(jobId)} variant="default">
                  Xem câu đã sửa
                </Button>
              </>
            }
          >
            {staleBannerText(staleList, cost)}
          </Notice>
        ) : null}
        {rebuild.isError ? <ErrorState variant="inline" error={rebuild.error} /> : null}
        {!stale && !rebuilding && review.total > 0 ? (
          <Notice
            tone="info"
            title={`Máy đánh dấu ${review.total} câu nên xem lại`}
            className="vd-fade-up"
            actions={
              <Button component={Link} to={`${paths.jobEditor(jobId)}?${EDITOR_REVIEW_PARAM}=1`} variant="default">
                Xem các câu này
              </Button>
            }
          >
            Video đã lồng tiếng xong. Bạn nghe thử, câu nào chưa ưng thì sửa rồi tạo lại video, chỉ câu đã sửa được đọc
            lại.
          </Notice>
        ) : null}
        {rebuilding ? (
          <Notice
            tone="info"
            title="Đang tạo lại video với các thay đổi"
            className="vd-fade-up"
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
          <section aria-labelledby="player-title" className={`${classes.card} ${classes.playerCard} vd-fade-up`}>
            <h2 id="player-title" className={classes.cardTitle}>
              Xem video lồng tiếng
            </h2>
            <ResultPlayer
              videoRef={videoRef}
              src={src}
              poster={jobData.thumbnail_url}
              playback={playback}
              duration={duration}
              audio={audio}
              onAudioChange={pickAudio}
              subtitle={subtitle}
              subtitlesOn={subsOn}
              onToggleSubtitles={() => setSubsOn((v) => !v)}
              muted={muted}
              onToggleMuted={() => setMuted((m) => !m)}
              onSeek={seek}
              note={note}
            />
          </section>
          <DownloadCard video={video} thumbnail={jobData.thumbnail_url} duration={duration} stale={stale} />
        </div>
      </PageContainer>
      <VideoSettings
        jobId={jobId}
        job={jobData}
        segments={segments}
        opened={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        stale={stale}
        cost={cost}
        onRebuild={() => rebuild.mutate()}
        rebuilding={rebuild.isPending}
      />
    </>
  );
}
