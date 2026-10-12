import { SegmentedControl, Select, TextInput } from '@mantine/core';
import { useId } from 'react';

import type { JobSort, JobStatusCounts } from '@/api/types';
import { IconCheck, IconGrid, IconList, IconSearch } from '@/shared/components/icons';
import { formatNumber } from '@/shared/format';

import classes from './Jobs.module.css';
import {
  JOB_FILTERS,
  JOB_LAYOUTS,
  JOB_SORTS,
  filterCount,
  type JobFilterKey,
  type JobLayout,
} from './jobsList';

export interface JobsToolbarProps {
  q: string;
  filter: JobFilterKey;
  sort: JobSort;
  layout: JobLayout;
  counts: JobStatusCounts | null;
  onQueryChange: (q: string) => void;
  onFilterChange: (filter: JobFilterKey) => void;
  onSortChange: (sort: JobSort) => void;
  onLayoutChange: (layout: JobLayout) => void;
}

/** Hàng tìm, Lọc (kèm số video mỗi mục), Sắp xếp và Lưới/Danh sách (prototype Jobs.dc.html). */
export function JobsToolbar(props: JobsToolbarProps) {
  const searchId = useId();
  const filterId = useId();
  const sortId = useId();
  const labels = new Map(JOB_FILTERS.map((f) => [f.key as string, f.label]));
  return (
    <div className={classes.toolbar}>
      <div className={classes.search}>
        <label htmlFor={searchId} className="vd-sr-only">
          Tìm theo tên video
        </label>
        <TextInput
          id={searchId}
          type="search"
          value={props.q}
          onChange={(event) => props.onQueryChange(event.currentTarget.value)}
          placeholder="Tìm theo tên video"
          leftSection={<IconSearch />}
        />
      </div>
      <div className={classes.field}>
        <label htmlFor={filterId} className={classes.fieldLabel}>
          Lọc
        </label>
        <Select
          id={filterId}
          className={classes.select}
          value={props.filter}
          allowDeselect={false}
          withCheckIcon={false}
          onChange={(value) => {
            if (value) props.onFilterChange(value as JobFilterKey);
          }}
          data={JOB_FILTERS.map((f) => ({
            value: f.key,
            label: `${f.label} (${formatNumber(filterCount(props.counts, f.key))})`,
          }))}
          renderOption={({ option, checked }) => (
            <span className={classes.option}>
              <span className={classes.optionLabel}>{labels.get(option.value) ?? option.label}</span>
              <span className={`${classes.optionCount} vd-num`}>
                {formatNumber(filterCount(props.counts, option.value as JobFilterKey))}
              </span>
              <span className={classes.optionCheck} aria-hidden="true">
                {checked ? <IconCheck size={16} /> : null}
              </span>
            </span>
          )}
        />
      </div>
      <div className={classes.toolbarEnd}>
        <div className={classes.field}>
          <label htmlFor={sortId} className={classes.fieldLabel}>
            Sắp xếp
          </label>
          <Select
            id={sortId}
            className={classes.select}
            value={props.sort}
            allowDeselect={false}
            withCheckIcon={false}
            onChange={(value) => {
              if (value) props.onSortChange(value as JobSort);
            }}
            data={JOB_SORTS.map((s) => ({ value: s.key, label: s.label }))}
            renderOption={({ option, checked }) => (
              <span className={classes.option}>
                <span className={classes.optionLabel}>{option.label}</span>
                <span className={classes.optionCheck} aria-hidden="true">
                  {checked ? <IconCheck size={16} /> : null}
                </span>
              </span>
            )}
          />
        </div>
        <SegmentedControl
          aria-label="Kiểu hiển thị"
          value={props.layout}
          onChange={(value) => props.onLayoutChange(value as JobLayout)}
          data={JOB_LAYOUTS.map((layout) => ({
            value: layout.key,
            label: (
              <span className={classes.layoutOption}>
                {layout.key === 'cards' ? <IconGrid size={16} /> : <IconList size={16} />}
                {layout.label}
              </span>
            ),
          }))}
        />
      </div>
    </div>
  );
}
