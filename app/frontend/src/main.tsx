// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from '@tanstack/react-router'
import './index.css'
import { router } from './router'
import { initTheme } from '@/lib/theme'
import { watchOtherTabs } from '@/lib/userScope'

// Wire the live system-preference listener. The .dark class itself was
// already applied by the inline no-flash script in index.html.
initTheme()
watchOtherTabs()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
