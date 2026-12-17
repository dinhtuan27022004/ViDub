import { Navigate, useParams } from 'react-router-dom';

import { paths } from '@/shared/routes';

/**
 * /jobs/:jobId/address — đường cũ của bước Ma trận xưng hô. Máy tự chọn cách xưng hô trước khi dịch, người dùng sửa
 * ma trận trong ngăn kéo Cách xưng hô của Duyệt phụ đề (docs/adr/1009), nên trang này chỉ chuyển hướng.
 */
export function AddressPage() {
  const { jobId = '' } = useParams();
  return <Navigate to={paths.jobEditorAddress(jobId)} replace />;
}
