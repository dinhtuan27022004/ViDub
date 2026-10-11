import { usePageTitle } from '@/shared/hooks/usePageTitle';

import classes from './MosPage.module.css';

/**
 * /eval/:setId — Khảo sát giọng lồng tiếng (F37): trang công khai, ưu tiên điện thoại, không thuộc khung nào;
 * 4 bước Bắt đầu, Kiểm tra tai nghe, Nghe và trả lời 30 câu, Hoàn tất; làm dở thì làm tiếp được
 * (prototype MosRate.dc.html).
 */
export function MosPage() {
  usePageTitle('Khảo sát giọng lồng tiếng');
  return (
    <main className={classes.main}>
      <h1 className={classes.title}>Khảo sát giọng lồng tiếng</h1>
    </main>
  );
}
