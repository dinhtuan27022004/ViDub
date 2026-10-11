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
 * /jobs/:jobId/address — Ma trận xưng hô (F73, F74): bảng người nói × người nghe, Tự xưng, Về gợi ý; Tiếp tục gọi address-matrix/approve rồi mở hộp "Đang dịch phụ đề" (prototype Address.dc.html).
 */
export function AddressPage() {
  usePageTitle('Ma trận xưng hô');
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
        journey={<JourneyBar jobId={jobId} current="address" progress={journeyProgress(job.data)} />}
      />
      <PageContainer>{job.isPending ? <LoadingState /> : null}</PageContainer>
    </>
  );
}
