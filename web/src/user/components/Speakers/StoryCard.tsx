import type { JobStory } from '@/api/types';

import classes from './Speakers.module.css';
import { characterText, ERA, relationText, TONE } from './storyModel';

export interface StoryCardProps {
  story: JobStory;
  /** speaker_id -> tên đang hiện trên trang. */
  nameOf: (id: string) => string;
  speakerIds: readonly string[];
}

/**
 * Thẻ "Máy hiểu kịch bản" (docs/adr/1011): tóm tắt phim, bối cảnh, hồ sơ từng nhân vật và vai vế giữa các nhân vật
 * mà máy dùng để chọn cách xưng hô. Sai ở đâu thì người dùng sửa tên, giọng ở đây và sửa xưng hô ở Sửa phụ đề.
 */
export function StoryCard({ story, nameOf, speakerIds }: StoryCardProps) {
  const setting = [story.era ? ERA[story.era] : null, story.tone ? `giọng ${TONE[story.tone] ?? story.tone}` : null]
    .filter((x): x is string => Boolean(x))
    .join(', ');
  const people = speakerIds
    .map((id) => ({ id, info: story.characters[id] }))
    .filter((x): x is { id: string; info: JobStory['characters'][string] } => x.info !== undefined)
    .map((x) => ({ id: x.id, text: characterText(x.info) }))
    .filter((x) => x.text);
  return (
    <section aria-label="Máy hiểu kịch bản" className={`${classes.card} ${classes.asideCard} ${classes.storyCard}`}>
      <div className={classes.summary}>
        <h2 className={classes.summaryTitle}>Máy hiểu kịch bản</h2>
        {story.summary ? <p className={classes.summaryText}>{story.summary}</p> : null}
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
          <>
            <h3 className={classes.storySub}>Quan hệ và vai vế</h3>
            <ul className={classes.storyList}>
              {story.relations.map((rel) => (
                <li key={`${rel.a}-${rel.b}`}>{relationText(rel, nameOf)}</li>
              ))}
            </ul>
          </>
        ) : null}
        <p className={classes.storyMeta}>
          Máy dựa vào đây để chọn cách các nhân vật gọi nhau. Chưa đúng thì sửa ở “Cách xưng hô” trong Sửa phụ đề.
        </p>
      </div>
    </section>
  );
}
