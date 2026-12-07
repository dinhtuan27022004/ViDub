import type { AddressMatrix } from '@/api/types';
import { ADDRESS_TERM_MAX } from '@/api/address';
import { formatNumber } from '@/shared/format';

import { SpeakerAvatar } from '../Speakers/SpeakerAvatar';
import { speakerInitials } from '../Speakers/speakerModel';

import classes from './Address.module.css';
import {
  cellEdited,
  cellKey,
  cellValue,
  findCell,
  GROUP_ID,
  GROUP_NAME,
  relationMeta,
  selfEdited,
  selfKey,
  selfValue,
  type PendingEdits,
} from './addressModel';

export interface AddressMatrixTableProps {
  matrix: AddressMatrix;
  edits: PendingEdits;
  disabled: boolean;
  onCellChange: (from: string, to: string, value: string) => void;
  onSelfChange: (speakerId: string, value: string) => void;
  onCellReset: (from: string, to: string) => void;
  onSelfReset: (speakerId: string) => void;
  /** Ô đang chọn (banner ví dụ). */
  onFocusKey: (key: string) => void;
  /** Rời một ô: lưu sớm phần đã sửa. */
  onLeave: () => void;
}

function inputId(from: string, to: string): string {
  return `mx-${from}-${to}`;
}

/** Bề rộng tối thiểu của bảng: cột tên 200px, mỗi cột người nghe ít nhất 128px (bảng gọn ở artboard là 960px). */
function tableMinWidth(columns: number): number {
  // Sàn 640 (trước là 960): trên điện thoại cột không bị kéo rộng tới mức vừa khít một cột, cột kế bên lộ mép
  // để người dùng biết còn cuộn ngang được. Khung rộng hơn thì bảng vẫn giãn đủ 100%.
  return Math.max(640, 200 + columns * 128);
}

/** Biểu tượng ↺ của nút "Về gợi ý". */
function ResetIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="3"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 12a8 8 0 1 0 2.4-5.7" />
      <path d="M4 4v4.5h4.5" />
    </svg>
  );
}

/**
 * Bảng "Người ở hàng gọi người ở cột như thế nào" (ma trận gọn của artboard): hàng là người nói, cột là người nghe
 * cộng "Cả nhóm"; mỗi ô một từ gọi, đường chéo là cách tự xưng; cặp không nói với nhau hiện gạch mờ. Mô tả quan hệ
 * của người nói, số câu và nhãn "Gợi ý"/"Tự xưng" không hiện chữ nhỏ mà nằm trong title và chữ cho trình đọc màn
 * hình; ô đã sửa có nút ↺ "Về gợi ý" ngay trong ô.
 */
export function AddressMatrixTable({
  matrix,
  edits,
  disabled,
  onCellChange,
  onSelfChange,
  onCellReset,
  onSelfReset,
  onFocusKey,
  onLeave,
}: AddressMatrixTableProps) {
  const columns = [
    ...matrix.speakers.map((s, index): { id: string; name: string; colorIndex: number | 'group' } => ({
      id: s.id,
      name: s.name,
      colorIndex: index,
    })),
    { id: GROUP_ID, name: GROUP_NAME, colorIndex: 'group' as const },
  ];

  return (
    <div className={classes.scroll}>
      <table className={classes.table} style={{ minWidth: tableMinWidth(columns.length) }}>
        <caption className="vd-sr-only">Người ở hàng gọi người ở cột như thế nào</caption>
        <colgroup>
          <col className={classes.cornerCol} />
          {columns.map((col) => (
            <col key={col.id} />
          ))}
        </colgroup>
        <thead>
          <tr>
            <th scope="col" className={classes.corner}>
              Người nói ↓ · Người nghe →
            </th>
            {columns.map((col) => (
              <th key={col.id} scope="col" className={classes.colHead} title={col.name}>
                <span className={classes.person}>
                  <SpeakerAvatar
                    text={col.id === GROUP_ID ? '··' : speakerInitials(col.name)}
                    colorIndex={col.colorIndex}
                    size={24}
                  />
                  <span className={classes.personName}>{col.name}</span>
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {matrix.speakers.map((row, rowIndex) => {
            const meta = relationMeta(row.relation);
            return (
              <tr key={row.id}>
                <th scope="row" className={classes.rowHead} title={`${row.name} · ${meta}`}>
                  <span className={classes.person}>
                    <SpeakerAvatar text={speakerInitials(row.name)} colorIndex={rowIndex} size={28} />
                    <span className={classes.personName}>{row.name}</span>
                  </span>
                  <span className="vd-sr-only">, {meta}</span>
                </th>
                {columns.map((col) => {
                  const id = inputId(row.id, col.id);
                  const descId = `${id}-mo-ta`;
                  if (col.id === row.id) {
                    const edited = selfEdited(matrix, row.id, edits);
                    return (
                      <td key={col.id} className={classes.cell}>
                        <div
                          className={classes.cellBox}
                          data-self="true"
                          data-edited={edited}
                          title={`Tự xưng · cách ${row.name} tự gọi mình khi nói chung${edited ? '' : ' · Gợi ý'}`}
                        >
                          <label className="vd-sr-only" htmlFor={id}>
                            {row.name} tự xưng là
                          </label>
                          <input
                            id={id}
                            type="text"
                            className={classes.input}
                            value={selfValue(matrix, row.id, edits)}
                            placeholder={matrix.suggested_self_terms[row.id] ?? 'tôi'}
                            maxLength={ADDRESS_TERM_MAX}
                            disabled={disabled}
                            aria-describedby={descId}
                            onChange={(e) => onSelfChange(row.id, e.currentTarget.value)}
                            onFocus={() => onFocusKey(selfKey(row.id))}
                            onBlur={onLeave}
                          />
                          <span id={descId} className="vd-sr-only">
                            Tự xưng{edited ? '' : ' · Gợi ý'}
                          </span>
                          {edited ? (
                            <button
                              type="button"
                              className={classes.reset}
                              title="Về gợi ý"
                              aria-label={`Về gợi ý cho cách ${row.name} tự xưng`}
                              disabled={disabled}
                              onClick={() => onSelfReset(row.id)}
                            >
                              <ResetIcon />
                            </button>
                          ) : null}
                        </div>
                      </td>
                    );
                  }
                  const cell = findCell(matrix, row.id, col.id);
                  if (!cell || cell.line_count === 0) {
                    return (
                      <td key={col.id} className={classes.cell}>
                        <div className={classes.none} title="Hai nhân vật này không nói chuyện trực tiếp">
                          <span aria-hidden="true">—</span>
                          <span className="vd-sr-only">
                            {row.name} và {col.name}: hai nhân vật này không nói chuyện trực tiếp
                          </span>
                        </div>
                      </td>
                    );
                  }
                  const edited = cellEdited(cell, edits);
                  const lines = `${formatNumber(cell.line_count)} câu`;
                  return (
                    <td key={col.id} className={classes.cell}>
                      <div
                        className={classes.cellBox}
                        data-edited={edited}
                        title={`${row.name} gọi ${col.name} · ${lines}${edited ? '' : ' · Gợi ý'}`}
                      >
                        <label className="vd-sr-only" htmlFor={id}>
                          {row.name} gọi {col.name} là
                        </label>
                        <input
                          id={id}
                          type="text"
                          className={classes.input}
                          value={cellValue(cell, edits)}
                          placeholder={cell.suggested_term ?? ''}
                          maxLength={ADDRESS_TERM_MAX}
                          disabled={disabled}
                          aria-describedby={descId}
                          onChange={(e) => onCellChange(row.id, col.id, e.currentTarget.value)}
                          onFocus={() => onFocusKey(cellKey(row.id, col.id))}
                          onBlur={onLeave}
                        />
                        <span id={descId} className="vd-sr-only">
                          {lines}
                          {edited ? '' : ' · Gợi ý'}
                        </span>
                        {edited ? (
                          <button
                            type="button"
                            className={classes.reset}
                            title="Về gợi ý"
                            aria-label={`Về gợi ý cho cách ${row.name} gọi ${col.name}`}
                            disabled={disabled}
                            onClick={() => onCellReset(row.id, col.id)}
                          >
                            <ResetIcon />
                          </button>
                        ) : null}
                      </div>
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
