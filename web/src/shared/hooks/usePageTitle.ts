import { useEffect } from 'react';

/** Tên app trên tab trình duyệt. */
export const APP_NAME = 'Lồng Tiếng Việt';

/** Đặt tiêu đề tab: "Dự án của tôi · Lồng Tiếng Việt". */
export function usePageTitle(title: string | null | undefined): void {
  useEffect(() => {
    document.title = title ? `${title} · ${APP_NAME}` : APP_NAME;
  }, [title]);
}
