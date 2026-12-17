/**
 * Theme Mantine của Lồng Tiếng Việt "Đỏ nhung": dựng từ tokens.ts, có giao diện sáng và tối.
 *
 * Kích thước nút: xs 32px, sm 38px (nút phụ trong thẻ), md 44px (mặc định), lg 50px (nút chính của form).
 * Biến thể nút: mặc định = nút chính nền xanh; `variant="default"` = nút phụ viền xám; `color="red"` = nút xoá
 * nền đỏ; `variant="outline" color="red"` = "Huỷ lồng tiếng" viền đỏ nhạt; `variant="light"` = nền nhạt có viền
 * (nút tải về, nút xoá dạng biểu tượng); `variant="subtle"` = nút dạng liên kết.
 */
import {
  ActionIcon,
  Badge,
  Button,
  Checkbox,
  Combobox,
  createTheme,
  defaultVariantColorsResolver,
  Input,
  InputWrapper,
  Loader,
  Menu,
  Modal,
  parseThemeColor,
  Popover,
  Progress,
  SegmentedControl,
  Select,
  Table,
  Tabs,
  Title,
  type CSSVariablesResolver,
  type MantineColorsTuple,
  type VariantColorsResolver,
} from '@mantine/core';

import classes from './mantine.module.css';
import { colorVariables, cssVariables, darkColor, font, lightColor, radius } from './tokens';

/** Đỏ nhung chủ đạo: shade 6 = #D7263D (nút chính), shade 7 = #B01F33 (hover). */
const brand: MantineColorsTuple = [
  '#FEF2F3',
  '#FDE3E6',
  '#FBC8CF',
  '#F6A1AD',
  '#EE6C7E',
  '#E5485C',
  '#D7263D',
  '#B01F33',
  '#8F1A2A',
  '#6B1420',
];

/** Thang xám trung tính (zinc): 0 nền phụ, 2 viền thẻ, 3 viền ô nhập, 6 chữ phụ, 9 chữ chính. */
const gray: MantineColorsTuple = [
  '#FAFAFA',
  '#F4F4F5',
  '#E4E4E7',
  '#D4D4D8',
  '#A1A1AA',
  '#71717A',
  '#52525B',
  '#3F3F46',
  '#27272A',
  '#18181B',
];

/** Thang tối của Mantine cho giao diện tối (0 chữ sáng nhất … 9 nền tối nhất). */
const dark: MantineColorsTuple = [
  '#E4E4E7',
  '#A1A1AA',
  '#8A8A93',
  '#71717A',
  '#3F3F46',
  '#2E2E33',
  '#232327',
  '#18181B',
  '#121214',
  '#0B0B0F',
];

/** Xanh dương cho trạng thái đang chạy (Đang xử lý). */
const blue: MantineColorsTuple = [
  '#EFF8FF',
  '#D1E9FF',
  '#B2DDFF',
  '#84CAFF',
  '#53B1FD',
  '#2E90FA',
  '#1570EF',
  '#175CD3',
  '#1849A9',
  '#194185',
];

const red: MantineColorsTuple = [
  '#FEF3F2',
  '#FEE4E2',
  '#FECDCA',
  '#FDA29B',
  '#F97066',
  '#F04438',
  '#B42318',
  '#912018',
  '#7A271A',
  '#55160C',
];

const green: MantineColorsTuple = [
  '#ECFDF3',
  '#DCFAE6',
  '#ABEFC6',
  '#75E0A7',
  '#47CD89',
  '#17B26A',
  '#067647',
  '#085D3A',
  '#074D31',
  '#053321',
];

const orange: MantineColorsTuple = [
  '#FFFAEB',
  '#FEF0C7',
  '#FEDF89',
  '#FEC84B',
  '#FDB022',
  '#F79009',
  '#B54708',
  '#93370D',
  '#7A2E0E',
  '#4E1D09',
];

const violet: MantineColorsTuple = [
  '#F4F3FF',
  '#EBE9FE',
  '#D9D6FE',
  '#BDB4FE',
  '#9B8AFB',
  '#7A5AF8',
  '#5925DC',
  '#4A1FB8',
  '#3E1C96',
  '#27115F',
];

/**
 * Biến thể `light` và `outline` theo prototype: nền nhạt có viền (shade 0 + viền shade 1) và nền trắng viền
 * nhạt (viền shade 3), chữ shade 6. Các biến thể khác giữ mặc định của Mantine.
 */
const variantColorResolver: VariantColorsResolver = (input) => {
  const base = defaultVariantColorsResolver(input);
  const parsed = parseThemeColor({ color: input.color ?? input.theme.primaryColor, theme: input.theme });
  if (!parsed.isThemeColor || parsed.shade !== undefined) return base;
  const palette = input.theme.colors[parsed.color];
  if (!palette) return base;
  if (input.variant === 'light') {
    return {
      background: palette[0],
      hover: palette[1],
      color: palette[6],
      hoverColor: palette[7],
      border: `1px solid ${palette[1]}`,
    };
  }
  if (input.variant === 'outline') {
    return {
      background: 'var(--vd-color-surface)',
      hover: palette[0],
      color: palette[6],
      hoverColor: palette[7],
      border: `1px solid ${palette[3]}`,
    };
  }
  return base;
};

interface ControlSize {
  height: string;
  paddingX: string;
  fontSize: string;
}

const BUTTON_SIZES: Record<string, ControlSize> = {
  xs: { height: '32px', paddingX: '11px', fontSize: '13px' },
  sm: { height: '38px', paddingX: '14px', fontSize: '14px' },
  md: { height: '44px', paddingX: '19px', fontSize: '15px' },
  lg: { height: '50px', paddingX: '23px', fontSize: '16px' },
  xl: { height: '54px', paddingX: '25px', fontSize: '16px' },
};

const INPUT_SIZES: Record<string, { height: string; fontSize: string }> = {
  xs: { height: '32px', fontSize: '13px' },
  sm: { height: '38px', fontSize: '14px' },
  md: { height: '44px', fontSize: '15px' },
  lg: { height: '48px', fontSize: '15px' },
  xl: { height: '52px', fontSize: '16px' },
};

const ICON_SIZES: Record<string, string> = { xs: '28px', sm: '34px', md: '38px', lg: '44px', xl: '50px' };

export const theme = createTheme({
  colors: { brand, gray, dark, blue, red, green, orange, violet },
  primaryColor: 'brand',
  primaryShade: { light: 6, dark: 5 },
  black: lightColor.text,
  white: '#FFFFFF',
  autoContrast: false,
  focusRing: 'auto',
  cursorType: 'pointer',
  // Người dùng chọn giảm chuyển động: Popover, Select, Modal của Mantine mở ngay, không chạy hiệu ứng (khớp với
  // khối prefers-reduced-motion trong global.css).
  respectReducedMotion: true,
  fontFamily: font.body,
  fontFamilyMonospace: font.mono,
  fontSmoothing: true,
  fontSizes: { xs: '12px', sm: '13px', md: '15px', lg: '16px', xl: '18px' },
  lineHeights: { xs: '1.4', sm: '1.45', md: '1.5', lg: '1.55', xl: '1.6' },
  spacing: { xs: '8px', sm: '12px', md: '16px', lg: '24px', xl: '32px' },
  radius: {
    xs: `${radius.xs}px`,
    sm: `${radius.sm}px`,
    md: `${radius.md}px`,
    lg: `${radius.lg}px`,
    xl: `${radius.xl}px`,
  },
  defaultRadius: 'md',
  shadows: {
    xs: 'var(--vd-shadow-card)',
    sm: 'var(--vd-shadow-raised)',
    md: 'var(--vd-shadow-menu)',
    lg: 'var(--vd-shadow-popover)',
    xl: 'var(--vd-shadow-dialog)',
  },
  headings: {
    fontFamily: font.body,
    fontWeight: '700',
    textWrap: 'wrap',
    sizes: {
      h1: { fontSize: 'clamp(28px, 2.6vw, 39px)', lineHeight: '1.1', fontWeight: '900' },
      h2: { fontSize: '21px', lineHeight: '1.25', fontWeight: '800' },
      h3: { fontSize: '17px', lineHeight: '1.35', fontWeight: '800' },
      h4: { fontSize: '15px', lineHeight: '1.4', fontWeight: '700' },
      h5: { fontSize: '14px', lineHeight: '1.4', fontWeight: '700' },
      h6: { fontSize: '13px', lineHeight: '1.4', fontWeight: '700' },
    },
  },
  variantColorResolver,
  components: {
    Button: Button.extend({
      defaultProps: { size: 'md', radius: 'md' },
      classNames: { root: classes.button },
      vars: (_theme, props) => {
        const size = BUTTON_SIZES[props.size ?? 'md'];
        if (!size) return { root: {} };
        return {
          root: {
            '--button-height': size.height,
            '--button-padding-x': props.variant === 'default' && props.size !== 'sm' ? '16px' : size.paddingX,
            '--button-fz': size.fontSize,
          },
        };
      },
    }),
    ActionIcon: ActionIcon.extend({
      defaultProps: { size: 'md', radius: 'md', variant: 'default' },
      classNames: { root: classes.actionIcon },
      vars: (_theme, props) => {
        const size = ICON_SIZES[typeof props.size === 'string' ? props.size : 'md'];
        return { root: size ? { '--ai-size': size } : {} };
      },
    }),
    Input: Input.extend({
      defaultProps: { size: 'md', radius: 'md' },
      classNames: { input: classes.input },
      vars: (_theme, props) => {
        const size = INPUT_SIZES[props.size ?? 'md'];
        return { wrapper: size ? { '--input-height': size.height, '--input-fz': size.fontSize } : {} };
      },
    }),
    InputWrapper: InputWrapper.extend({
      classNames: { label: classes.label, description: classes.description, error: classes.error },
    }),
    Checkbox: Checkbox.extend({
      // Ô 18px, nhãn 15px như "Ghi nhớ tôi trên máy này trong 7 ngày".
      defaultProps: { radius: 'xs', size: 'md' },
      vars: () => ({ root: { '--checkbox-size': '18px' } }),
    }),
    SegmentedControl: SegmentedControl.extend({
      defaultProps: { radius: 'md' },
      classNames: { root: classes.segmentedRoot, indicator: classes.segmentedIndicator, label: classes.segmentedLabel },
    }),
    Tabs: Tabs.extend({
      defaultProps: { variant: 'default' },
      classNames: { list: classes.tabsList, tab: classes.tab },
    }),
    Menu: Menu.extend({
      defaultProps: { shadow: 'md', radius: 'lg' },
      classNames: { dropdown: classes.dropdown, item: classes.menuItem },
    }),
    Popover: Popover.extend({
      defaultProps: { shadow: 'lg', radius: 'xl' },
    }),
    Combobox: Combobox.extend({
      classNames: { dropdown: classes.dropdown, option: classes.option },
    }),
    Select: Select.extend({
      defaultProps: { allowDeselect: false, checkIconPosition: 'right' },
      classNames: { dropdown: classes.dropdown, option: classes.option },
    }),
    Modal: Modal.extend({
      defaultProps: {
        radius: 'xl',
        centered: true,
        padding: 28,
        overlayProps: { color: '#09090B', backgroundOpacity: 0.5, blur: 3 },
      },
      classNames: { content: classes.modalContent, title: classes.modalTitle },
    }),
    Progress: Progress.extend({
      defaultProps: { size: 8, radius: 'xl', transitionDuration: 200 },
      classNames: { root: classes.progressRoot },
    }),
    Table: Table.extend({
      classNames: { th: classes.tableTh, td: classes.tableTd },
    }),
    Title: Title.extend({
      classNames: { root: classes.title },
    }),
    Badge: Badge.extend({
      defaultProps: { radius: 'sm' },
      classNames: { root: classes.badge },
    }),
    Loader: Loader.extend({
      defaultProps: { color: 'brand', type: 'oval' },
    }),
  },
});

/** Biến CSS `--vd-*`: phần chung lên :root, màu và bóng đổ theo giao diện sáng/tối. */
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: cssVariables(),
  light: {
    ...colorVariables('light'),
    '--mantine-color-body': lightColor.bg,
    '--mantine-color-text': lightColor.text,
    '--mantine-color-dimmed': lightColor.muted,
    '--mantine-color-default': lightColor.surface,
    '--mantine-color-default-border': lightColor.borderStrong,
    '--mantine-color-placeholder': lightColor.placeholder,
    '--mantine-color-anchor': lightColor.primary,
  },
  dark: {
    ...colorVariables('dark'),
    '--mantine-color-body': darkColor.bg,
    '--mantine-color-text': darkColor.text,
    '--mantine-color-dimmed': darkColor.muted,
    '--mantine-color-default': darkColor.surface,
    '--mantine-color-default-hover': darkColor.surfaceAlt,
    '--mantine-color-default-border': darkColor.borderStrong,
    '--mantine-color-default-color': darkColor.text,
    '--mantine-color-placeholder': darkColor.placeholder,
    '--mantine-color-anchor': darkColor.primary,
  },
});
