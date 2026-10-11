import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';

/**
 * /admin/eval — Khảo sát chất lượng (F36, F38, F64): các bộ khảo sát, chia sẻ link, kết quả theo câu hỏi, tải CSV, xoá lượt trả lời theo mã (prototype Eval.dc.html).
 */
export function MosResultsPage() {
  usePageTitle('Khảo sát chất lượng');
  return <AdminPageHeader title="Khảo sát chất lượng" />;
}
