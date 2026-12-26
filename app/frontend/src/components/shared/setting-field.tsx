// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { HintTip } from '@/components/hint-tip'
import { Badge, type BadgeProps } from '@/components/reui/badge'
import {
  Field, FieldContent, FieldDescription, FieldLabel, FieldSeparator, FieldTitle,
} from '@/components/ui/field'
import { cn } from '@/lib/utils'

export interface SettingFieldProps {
  title: string
  children: ReactNode
  /** 控件是单个输入框时，标题渲染成指向它的 label。 */
  labelFor?: string
  /** 隐含行为放进标题旁的问号，不占一行。 */
  hint?: string
  badge?: { variant: BadgeProps['variant']; label: string }
  /** 只放本身就是数据或状态的话（「测试连接后回填」「至少 8 位」），标题说得清的不用重复。 */
  description?: string
  contentClassName?: string
  /** 最后一行不画分隔线。 */
  last?: boolean
}

/* 左列宽度封顶，右列定宽：控件不随标题长短忽宽忽窄。断点按外层 FieldGroup 的宽度算。 */
const LEFT = cn('flex flex-1 flex-col gap-0.5', 'min-w-0 @md/field-group:max-w-sm')
const RIGHT = cn('@md/field-group:w-78', 'min-w-0')

/*
 * 设置卡里的一行：左边名称（和可选的说明、问号、徽标），右边控件，窄的时候上下排。
 * 只有标题时和控件居中对齐；有说明时左边是两行，跟控件顶端对齐（responsive 自带
 * 的 items-start）。两条都是 items-*，只能靠 ! 压过去。
 */
export function SettingField(props: SettingFieldProps) {
  const row = (
    <Field
      orientation="responsive"
      className={cn('p-4 gap-4', !props.description && '@md/field-group:items-center!')}
    >
      <Label {...props} />
      <FieldContent className={cn(RIGHT, props.contentClassName)}>{props.children}</FieldContent>
    </Field>
  )
  if (props.last) return row
  return (
    <>
      {row}
      <FieldSeparator />
    </>
  )
}

/** 左列：标题行（名称、问号、徽标），下面可选一行说明。 */
function Label({ title, labelFor, hint, badge, description }: SettingFieldProps) {
  const name = labelFor === undefined ? <FieldTitle>{title}</FieldTitle> : <FieldLabel htmlFor={labelFor}>{title}</FieldLabel>
  const tag = badge && <Badge size="default" variant={badge.variant}>{badge.label}</Badge>
  return (
    <div className={LEFT}>
      <div className="flex flex-wrap gap-2 items-center">
        {name}
        {hint ? <HintTip text={hint} /> : null}
        {tag}
      </div>
      {description === undefined ? null : <FieldDescription className="text-xs">{description}</FieldDescription>}
    </div>
  )
}
