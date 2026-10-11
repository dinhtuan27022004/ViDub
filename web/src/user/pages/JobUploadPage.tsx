import { useQuery } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';

import { jobQuery } from '@/api/queries';
import { ErrorState } from '@/shared/components/ErrorState';
import { LoadingState } from '@/shared/components/LoadingState';
import { useJobEvents } from '@/shared/hooks/useJobEvents';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { JobHeader } from '../components/JobHeader';
import { PageContainer } from '../components/PageContainer';

/**
 * /jobs/new và /jobs/:jobId — Tải lên và xử lý (F01, F02, F05, F06): form chọn video và ngôn ngữ, gửi bằng XHR
 * (upload() trong src/api/client.ts), tracker 5 mục theo SSE, tự chuyển sang Thông tin nhân vật sau 1,5 giây.
 * Trang này không có thanh hành trình (prototype JobProgress.dc.html).
 */
export function JobUploadPage() {
  usePageTitle('Tải lên và xử lý');
  const { jobId } = useParams();
  const job = useQuery({ ...jobQuery(jobId ?? ''), enabled: Boolean(jobId) });
  useJobEvents(jobId);

  if (!jobId) {
    return <JobHeader title="Lồng tiếng video mới" />;
  }
  if (job.isError) {
    return (
      <PageContainer>
        <ErrorState error={job.error} onRetry={() => void job.refetch()} />
      </PageContainer>
    );
  }
  return (
    <>
      <JobHeader title={job.data?.title ?? ''} />
      {job.isPending ? (
        <PageContainer>
          <LoadingState />
        </PageContainer>
      ) : null}
    </>
  );
}
