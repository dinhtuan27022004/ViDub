import { useQuery } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';

import { jobQuery } from '@/api/queries';
import { ErrorState } from '@/shared/components/ErrorState';
import { LoadingState } from '@/shared/components/LoadingState';
import { useJobEvents } from '@/shared/hooks/useJobEvents';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { JobHeader } from '../components/JobHeader';
import { journeyProgress } from '../components/journey';
import { JourneyBar } from '../components/JourneyBar';
import { PageContainer } from '../components/PageContainer';

/**
 * /jobs/:jobId/result — Xem và tải về, bước 4 Hoàn thành (F26, F27, F13): xem video lồng tiếng có phụ đề song ngữ, tải MP4; banner nhắc tạo lại khi có câu sửa sau (prototype Result.dc.html).
 */
export function ResultPage() {
  usePageTitle('Xem và tải về');
  const { jobId = '' } = useParams();
  const job = useQuery(jobQuery(jobId));
  useJobEvents(jobId);

  if (job.isError) {
    return (
      <PageContainer>
        <ErrorState error={job.error} onRetry={() => void job.refetch()} />
      </PageContainer>
    );
  }
  return (
    <>
      <JobHeader
        title={job.data?.title ?? ''}
        journey={<JourneyBar jobId={jobId} current="result" progress={journeyProgress(job.data)} />}
      />
      <PageContainer>{job.isPending ? <LoadingState /> : null}</PageContainer>
    </>
  );
}
