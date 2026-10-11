/**
 * Theme Mantine của Lồng Tiếng Việt: dựng từ token của prototype (tokens.ts). Chỉ có giao diện sáng.
 *
 * Kích thước nút: xs 32px, sm 36px (nút phụ trong thẻ), md 44px (mặc định), lg 48px (nút chính của form).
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
import { color, cssVariables, font, radius, shadow } from './tokens';

/** Xanh chủ đạo: shade 6 = #2348C9 (nút chính), shade 7 = #1A3699 (hover). */
const brand: MantineColorsTuple = [
  '#E8EDFC',
  '#C9D4F6',
  '#9DB0EE',
  '#8EA6F5',
  '#6F89E0',
  '#4A68D6',
  '#2348C9',
  '#1A3699',
  '#142B7A',
  '#0E1F5A',
];

/** Thang xám của prototype: 0 nền trang, 3 viền thẻ, 4 viền ô nhập, 7 chữ phụ, 9 chữ chính. */
const gray: MantineColorsTuple = [
  '#F5F6F8',
  '#EEF0F3',
  '#E8EAED',
  '#DDE1E7',
  '#B9C0CA',
  '#9AA1AD',
  '#7A808C',
  '#5A6170',
  '#4A5160',
  '#14171C',
];

const red: MantineColorsTuple = [
  '#FDE8E7',
  '#F5C2BE',
  '#F4B7B2',
  '#E7A39C',
  '#E0645A',
  '#D92D20',
  '#B42318',
  '#951D14',
  '#7A170F',
  '#5C110B',
];

const green: MantineColorsTuple = [
  '#F2FAF5',
  '#E3F4EA',
  '#B6DEC5',
  '#86C9A0',
  '#4FB078',
  '#1F9D55',
  '#146C3A',
  '#11592F',
  '#0D4625',
  '#09331B',
];

const orange: MantineColorsTuple = [
  '#FDF0DC',
  '#F8E3BD',
  '#F1D29F',
  '#E8B565',
  '#D98A1F',
  '#B4540A',
  '#8A4B00',
  '#743F00',
  '#5E3300',
  '#472600',
];

const violet: MantineColorsTuple = [
  '#F5F3FE',
  '#EFEAFD',
  '#D5CBF6',
  '#B3A2EE',
  '#8F78E2',
  '#7259D4',
  '#5B3CC4',
  '#4A30A3',
  '#3A2581',
  '#2A1B5E',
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
      background: color.surface,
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
  xs: { height: '32px', paddingX: '10px', fontSize: '13px' },
  sm: { height: '36px', paddingX: '12px', fontSize: '14px' },
  md: { height: '44px', paddingX: '18px', fontSize: '15px' },
  lg: { height: '48px', paddingX: '18px', fontSize: '16px' },
  xl: { height: '52px', paddingX: '22px', fontSize: '16px' },
};

const INPUT_SIZES: Record<string, { height: string; fontSize: string }> = {
  xs: { height: '32px', fontSize: '13px' },
  sm: { height: '40px', fontSize: '14px' },
  md: { height: '44px', fontSize: '15px' },
  lg: { height: '48px', fontSize: '16px' },
  xl: { height: '52px', fontSize: '16px' },
};

const ICON_SIZES: Record<string, string> = { xs: '28px', sm: '36px', md: '40px', lg: '44px', xl: '48px' };

export const theme = createTheme({
  colors: { brand, gray, red, green, orange, violet },
  primaryColor: 'brand',
  primaryShade: 6,
  black: color.text,
  white: color.surface,
  autoContrast: false,
  focusRing: 'auto',
  cursorType: 'pointer',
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
    xs: shadow.card,
    sm: shadow.raised,
    md: shadow.menu,
    lg: shadow.popover,
    xl: shadow.dialog,
  },
  headings: {
    fontFamily: font.body,
    fontWeight: '700',
    textWrap: 'wrap',
    sizes: {
      h1: { fontSize: 'clamp(22px, 2.2vw, 24px)', lineHeight: '1.25' },
      h2: { fontSize: '18px', lineHeight: '1.3' },
      h3: { fontSize: '16px', lineHeight: '1.4', fontWeight: '600' },
      h4: { fontSize: '15px', lineHeight: '1.4', fontWeight: '600' },
      h5: { fontSize: '14px', lineHeight: '1.4', fontWeight: '600' },
      h6: { fontSize: '13px', lineHeight: '1.4', fontWeight: '600' },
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
        overlayProps: { color: color.text, backgroundOpacity: 0.45 },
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

/** Biến CSS `--vd-*` (token) và vài biến Mantine chỉnh theo prototype; chỉ có giao diện sáng. */
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: cssVariables(),
  light: {
    '--mantine-color-dimmed': color.muted,
    '--mantine-color-default-border': color.borderStrong,
    '--mantine-color-placeholder': color.placeholder,
    '--mantine-color-anchor': color.primary,
  },
  dark: {},
});
