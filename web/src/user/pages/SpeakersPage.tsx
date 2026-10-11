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
 * /jobs/:jobId/speakers — Thông tin nhân vật (F18–F22, F25, F75): mỗi nhân vật một tab, Giọng Việt 3 chế độ, Tóm tắt; Tiếp tục gọi speakers/confirm rồi mở hộp "Đang chuẩn bị ma trận xưng hô" (prototype Speakers.dc.html).
 */
export function SpeakersPage() {
  usePageTitle('Thông tin nhân vật');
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
        journey={<JourneyBar jobId={jobId} current="speakers" progress={journeyProgress(job.data)} />}
      />
      <PageContainer>{job.isPending ? <LoadingState /> : null}</PageContainer>
    </>
  );
}
