import type { MosResults } from '@/api/adminEval';
import { ErrorState } from '@/shared/components/ErrorState';
import { LoadingState } from '@/shared/components/LoadingState';

import classes from './Eval.module.css';
import { HUMAN_REF, quickSummary, score2, voiceInfo } from './evalModel';

export interface ReadingPanelProps {
  results: MosResults | undefined;
  error: unknown;
  onRetry: () => void;
}

/** Tab Đọc kết quả: tóm tắt bằng lời (chưa đủ chắc khi CI chồng nhau) và cách đọc kết quả. */
export function ReadingPanel({ results, error, onRetry }: ReadingPanelProps) {
  if (!results) {
    return error ? <ErrorState error={error} onRetry={onRetry} /> : <LoadingState label="Đang tính kết quả khảo sát…" />;
  }
  const quick = quickSummary(results.systems);
  const ref = results.systems.find((r) => r.system === HUMAN_REF);
  const ttsCount = results.systems.filter((r) => !voiceInfo(r.system).ref).length;

  return (
    <section aria-label="Đọc kết quả" className={classes.row}>
      <div className={classes.card}>
        <h2 className={classes.h2}>Đọc nhanh</h2>
        {quick.length === 0 && !ref ? (
          <p className={classes.sub}>Cần ít nhất hai giọng có điểm để so sánh.</p>
        ) : (
          <ul className={classes.readList}>
            {quick.map((q) => (
              <li key={q.criterion}>
                <strong>{q.criterion}:</strong> {q.text}
              </li>
            ))}
            {ref?.naturalness ? (
              <li>
                Giọng người thật được {score2(ref.naturalness.mean)} điểm về độ tự nhiên. Đây là mốc để so với {ttsCount}{' '}
                giọng lồng tiếng tự động.
              </li>
            ) : null}
          </ul>
        )}
      </div>
      <div className={classes.card}>
        <h2 className={classes.h2}>Cách đọc kết quả</h2>
        <ul className={classes.readList}>
          <li>Điểm là trung bình của mọi người nghe. Mỗi người chấm một lần cho mỗi đoạn.</li>
          <li>
            Khi hai giọng chênh nhau ít, kết quả ghi “chưa đủ chắc” thay vì xếp hơn kém. Mời thêm người nghe sẽ giúp kết
            quả rõ hơn.
          </li>
          {ref ? (
            <li>Giọng người thật không tính độ giống giọng gốc, vì người đọc khác người trong phim.</li>
          ) : null}
          <li>
            Khớp thời gian chỉ chấm cho các giọng biết chỉnh độ dài câu cho vừa lúc nhân vật nói. Người nghe xem đoạn đó
            kèm video rồi mới chấm.
          </li>
          <li>
            Chữ cạnh điểm là mức gần nhất trên thang chấm, ví dụ 3,48 ghi “Tạm được” còn 3,52 ghi “Tốt”. Khi so hai giọng,
            bạn xem phần Đọc nhanh thay vì chỉ nhìn chữ.
          </li>
        </ul>
      </div>
    </section>
  );
}
