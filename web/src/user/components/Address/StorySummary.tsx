import type { JobStory } from '@/api/types';

import classes from './Address.module.css';
import { characterText, ERA, relationText, TONE } from './storyModel';

export interface StorySummaryProps {
  story: JobStory;
  /** Nhân vật theo thứ tự của ma trận. */
  speakers: readonly { id: string; name: string }[];
}

/**
 * "Máy hiểu gì về phim" ở đầu ngăn Cách xưng hô (UC08 bước 2, docs/adr/1011): tóm tắt, bối cảnh, hồ sơ nhân vật và
 * quan hệ, vai vế mà máy dùng để chọn từ gọi. Thu gọn mặc định; từ gọi và tự xưng nằm ở danh sách bên dưới.
 */
export function StorySummary({ story, speakers }: StorySummaryProps) {
  const nameOf = (id: string) => speakers.find((s) => s.id === id)?.name ?? id;
  const setting = [story.era ? ERA[story.era] : null, story.tone ? `giọng ${TONE[story.tone] ?? story.tone}` : null]
    .filter((x): x is string => Boolean(x))
    .join(', ');
  const people = speakers
    .map((s) => ({ id: s.id, info: story.characters[s.id] }))
    .filter((x): x is { id: string; info: JobStory['characters'][string] } => x.info !== undefined)
    .map((x) => ({ id: x.id, text: characterText(x.info) }))
    .filter((x) => x.text);
  return (
    <details className={classes.story}>
      <summary className={classes.storySummary}>
        Máy hiểu gì về phim
        <svg
          className={classes.storyChevron}
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="m6 9 6 6 6-6" />
        </svg>
      </summary>
      <div className={classes.storyBody}>
        {story.summary ? <p className={classes.storyText}>{story.summary}</p> : null}
        {setting ? <p className={classes.storyMeta}>Bối cảnh: {setting}</p> : null}
        {people.length > 0 ? (
          <ul className={classes.storyList}>
            {people.map((p) => (
              <li key={p.id}>
                <strong>{nameOf(p.id)}</strong>: {p.text}
              </li>
            ))}
          </ul>
        ) : null}
        {story.relations.length > 0 ? (
          <ul className={classes.storyList} aria-label="Quan hệ và vai vế">
            {story.relations.map((rel) => (
              <li key={`${rel.a}-${rel.b}`}>{relationText(rel, nameOf)}</li>
            ))}
          </ul>
        ) : null}
        <p className={classes.storyMeta}>Máy dựa vào đây để chọn cách gọi nhau; chỗ nào chưa đúng bạn sửa ngay bên dưới.</p>
      </div>
    </details>
  );
}
