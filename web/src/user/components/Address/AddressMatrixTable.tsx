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

/**
 * Bảng "Người ở hàng gọi người ở cột như thế nào": hàng là người nói (kèm dòng mô tả quan hệ), cột là người nghe
 * cộng "Cả nhóm"; mỗi ô một từ gọi kèm số câu và nhãn "Gợi ý" hoặc nút "Về gợi ý"; đường chéo là cách tự xưng;
 * cặp không nói với nhau hiện "—".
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
      <table className={classes.table}>
        <caption className="vd-sr-only">Người ở hàng gọi người ở cột như thế nào</caption>
        <thead>
          <tr>
            <th scope="col" className={classes.corner}>
              Người nói ↓ · Người nghe →
            </th>
            {columns.map((col) => (
              <th key={col.id} scope="col" className={classes.colHead}>
                <span className={classes.person}>
                  <SpeakerAvatar
                    text={col.id === GROUP_ID ? '··' : speakerInitials(col.name)}
                    colorIndex={col.colorIndex}
                    size={24}
                  />
                  {col.name}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {matrix.speakers.map((row, rowIndex) => (
            <tr key={row.id}>
              <th scope="row" className={classes.rowHead}>
                <span className={classes.person}>
                  <SpeakerAvatar text={speakerInitials(row.name)} colorIndex={rowIndex} size={24} />
                  {row.name}
                </span>
                <span className={classes.rowMeta}>{relationMeta(row.relation)}</span>
              </th>
              {columns.map((col) => {
                if (col.id === row.id) {
                  const edited = selfEdited(matrix, row.id, edits);
                  const id = inputId(row.id, col.id);
                  return (
                    <td key={col.id} className={classes.cell}>
                      <div className={classes.cellBox}>
                        <label className="vd-sr-only" htmlFor={id}>
                          {row.name} tự xưng là
                        </label>
                        <input
                          id={id}
                          type="text"
                          className={classes.input}
                          data-edited={edited}
                          value={selfValue(matrix, row.id, edits)}
                          placeholder={matrix.suggested_self_terms[row.id] ?? 'tôi'}
                          maxLength={ADDRESS_TERM_MAX}
                          disabled={disabled}
                          title="Cách tự xưng khi nói chung"
                          onChange={(e) => onSelfChange(row.id, e.currentTarget.value)}
                          onFocus={() => onFocusKey(selfKey(row.id))}
                          onBlur={onLeave}
                        />
                        <span className={classes.cellFoot}>
                          <span>Tự xưng</span>
                          {edited ? (
                            <button
                              type="button"
                              className={classes.reset}
                              aria-label={`Về gợi ý cho cách ${row.name} tự xưng`}
                              disabled={disabled}
                              onClick={() => onSelfReset(row.id)}
                            >
                              Về gợi ý
                            </button>
                          ) : (
                            <span className={classes.suggested}>Gợi ý</span>
                          )}
                        </span>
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
                const id = inputId(row.id, col.id);
                return (
                  <td key={col.id} className={classes.cell}>
                    <div className={classes.cellBox}>
                      <label className="vd-sr-only" htmlFor={id}>
                        {row.name} gọi {col.name} là
                      </label>
                      <input
                        id={id}
                        type="text"
                        className={classes.input}
                        data-edited={edited}
                        value={cellValue(cell, edits)}
                        placeholder={cell.suggested_term ?? ''}
                        maxLength={ADDRESS_TERM_MAX}
                        disabled={disabled}
                        onChange={(e) => onCellChange(row.id, col.id, e.currentTarget.value)}
                        onFocus={() => onFocusKey(cellKey(row.id, col.id))}
                        onBlur={onLeave}
                      />
                      <span className={classes.cellFoot}>
                        <span className="vd-num">{formatNumber(cell.line_count)} câu</span>
                        {edited ? (
                          <button
                            type="button"
                            className={classes.reset}
                            aria-label={`Về gợi ý cho cách ${row.name} gọi ${col.name}`}
                            disabled={disabled}
                            onClick={() => onCellReset(row.id, col.id)}
                          >
                            Về gợi ý
                          </button>
                        ) : (
                          <span className={classes.suggested}>Gợi ý</span>
                        )}
                      </span>
                    </div>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
