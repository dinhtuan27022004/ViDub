/** Phiên quản trị: GET /api/v1/admin/auth/me (cookie admin_session 8 giờ, SameSite=Strict). */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';

import { adminLogout, adminMeQuery } from '@/api/admin';
import { paths } from '@/shared/routes';

export function useAdminMe() {
  return useQuery(adminMeQuery());
}

/** Đăng xuất khu quản trị (POST /api/v1/admin/auth/logout), bỏ cache rồi về /admin/login. */
export function useAdminLogout() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: adminLogout,
    onSuccess: () => {
      // Rời trang trước rồi mới bỏ cache của phiên cũ.
      navigate(paths.admin.login, { replace: true });
      client.clear();
    },
  });
}
