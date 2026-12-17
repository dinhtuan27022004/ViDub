/**
 * Phiên người dùng: GET /api/v1/auth/me. RequireUser bảo đảm dữ liệu đã có trước khi trang trong khu người dùng
 * được vẽ, nên trong trang có thể dùng `useMe().data` (luôn có sau guard).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';

import { logout } from '@/api/auth';
import { meQuery } from '@/api/queries';
import { paths } from '@/shared/routes';

export function useMe() {
  return useQuery(meQuery());
}

/** Đăng xuất: xoá cookie phiên (POST /api/v1/auth/logout), bỏ toàn bộ cache rồi về /login. */
export function useLogout() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: logout,
    onSuccess: () => {
      // Rời trang trước rồi mới bỏ cache của phiên cũ.
      navigate(paths.login, { replace: true });
      client.clear();
    },
  });
}
