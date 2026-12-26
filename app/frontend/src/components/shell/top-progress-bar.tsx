// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { useRouterState } from '@tanstack/react-router'

/*
 * 换页时视口顶上那条 2px 的进度线。懒加载的页面代码通常 100–200ms 就到，
 * 这段时间在空白正文中间转圈像是页面坏了，顶上走一条线读起来是「点的东西在路上」。
 *
 * 开始和结束都听路由自己的状态，不猜点击。首次打开、只改查询参数（如清掉深链接）
 * 都不算换页，不显示；一帧之内就到的也不显示。线挂在 Suspense 外面，
 * 否则页面一到它就跟着卸载，走不完最后一段。
 */

const SHOW_AT_LEAST_MS = 150
const FILL_MS = 180
const FADE_MS = 200

type Stage = 'hidden' | 'growing' | 'complete' | 'leaving'

const STYLE: Record<Exclude<Stage, 'hidden'>, CSSProperties> = {
  // 一开始很快、越往后越慢，停在九成等路由。
  growing: { width: '90%', opacity: 1, transition: 'width 2.6s cubic-bezier(0.08, 0.82, 0.17, 1)' },
  complete: { width: '100%', opacity: 1, transition: `width ${FILL_MS}ms cubic-bezier(0.22, 1, 0.36, 1)` },
  leaving: { width: '100%', opacity: 0, transition: `opacity ${FADE_MS}ms ease-out` },
}

export function TopProgressBar() {
  const loading = useRouterState({
    select: (s) => s.isLoading && !!s.resolvedLocation && s.resolvedLocation.pathname !== s.location.pathname,
  })
  const [stage, setStage] = useState<Stage>('hidden')
  // growing 要先以 0 宽画一帧，过渡才有起点。
  const [armed, setArmed] = useState(false)
  const since = useRef(0)

  useEffect(() => {
    const timers: number[] = []
    const after = (ms: number, fn: () => void) => timers.push(window.setTimeout(fn, ms))
    let frame = 0

    if (loading) {
      frame = requestAnimationFrame(() => {
        since.current = performance.now()
        setArmed(false)
        setStage('growing')
        frame = requestAnimationFrame(() => setArmed(true))
      })
    } else if (since.current) {
      const shown = performance.now() - since.current
      since.current = 0
      after(Math.max(0, SHOW_AT_LEAST_MS - shown), () => {
        setStage('complete')
        after(FILL_MS, () => {
          setStage('leaving')
          after(FADE_MS, () => setStage('hidden'))
        })
      })
    } else {
      // 没来得及显示就到了；上一条线可能正收尾到一半，一并收掉。
      after(0, () => setStage('hidden'))
    }
    return () => {
      cancelAnimationFrame(frame)
      timers.forEach((id) => window.clearTimeout(id))
    }
  }, [loading])

  if (stage === 'hidden') return null
  const style = stage === 'growing' && !armed ? { width: '0%', opacity: 1 } : STYLE[stage]
  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-x-0 top-0 z-[100] h-0.5">
      <div className="h-full origin-left bg-primary will-change-[width,opacity]" style={style} />
    </div>
  )
}
