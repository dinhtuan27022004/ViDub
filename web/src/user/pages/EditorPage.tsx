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
 * /jobs/:jobId/editor — Duyệt phụ đề (F08, F09, F12, F13, F15, F21, F70, F76): video, dòng thời gian theo nhân vật, danh sách câu ảo; Tiếp tục gọi approve rồi mở hộp "Đang lồng tiếng" (prototype Editor.dc.html).
 */
export function EditorPage() {
  usePageTitle('Duyệt phụ đề');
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
        journey={<JourneyBar jobId={jobId} current="editor" progress={journeyProgress(job.data)} />}
      />
      <PageContainer>{job.isPending ? <LoadingState /> : null}</PageContainer>
    </>
  );
}
