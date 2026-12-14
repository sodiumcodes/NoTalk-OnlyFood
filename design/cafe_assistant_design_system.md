---
name: "Cafe Assistant — Design System"
description: "Warm, cozy, modern premium-casual design system for a multi-cafe chat-based ordering experience in India."
---

## Overview

Cafe Assistant blends the tactile warmth of a neighborhood specialty coffee bar with the effortless clarity of a modern messaging app. Built for Indian cafes (currency ₹), it pairs creamy parchment grounds, roasted espresso typography, and terracotta accents with soft layered elevation and generous rounded corners.

The interface prioritizes calm scannability, 44px+ touch targets, and clear semantic feedback across discovery, conversational ordering, cart management, and kitchen operations—never feeling corporate or generic.

## Colors

The palette is anchored by warm cream (`#FAF6F0`) and crisp white (`#FFFFFF`) surfaces, grounded by deep espresso (`#2B1D14`) ink and subtle latte borders (`#EADFD2`). Warm terracotta (`#C8663A`, hover `#B05729`) drives primary actions and user chat bubbles, while sage green (`#5E8C61`), amber (`#E7A33B`), and brick red (`#C0392B`) carry semantic meaning for adding/success, allergen warnings, and order cancellation.

```yaml
colors:
  cream: "#FAF6F0"
  surface: "#FFFFFF"
  on-surface: "#2B1D14"
  surface-warm: "#F5EFE6"
  surface-elevated: "#FFFFFF"
  espresso: "#2B1D14"
  taupe: "#8A7A6B"
  taupe-accessible: "#6A5C4E"
  border-subtle: "#EADFD2"
  terracotta: "#C8663A"
  terracotta-hover: "#B05729"
  terracotta-tint: "#FFEDE7"
  on-terracotta-tint: "#591D00"
  sage: "#5E8C61"
  sage-hover: "#4C754F"
  sage-tint: "#E8F3E9"
  on-sage-tint: "#0A3816"
  amber: "#E7A33B"
  amber-tint: "#FFF4E0"
  on-amber-tint: "#452B00"
  brick-red: "#C0392B"
  brick-red-hover: "#A22D21"
  brick-red-tint: "#FDEDEB"
  on-brick-red-tint: "#690001"
  primary: "#9B441B"
  on-primary: "#FFFFFF"
  secondary: "#3C6840"
  on-secondary: "#FFFFFF"
  error: "#B02D21"
  on-error: "#FFFFFF"
  scrim: "#2B1D14"
```

## Typography

**Fraunces** brings friendly, organic warmth to display titles and cafe headings, while **Inter** provides crisp, legible body copy for chat messages (15–16px), dish descriptions, and metadata (12–13px). **JetBrains Mono** renders tabular countdown timers and order reference numbers cleanly. Prices always use `font-semibold` with `tabular-nums`.

Icons: Lucide

```yaml
typography:
  display-lg:
    fontFamily: "Fraunces"
    fontSize: 36px
    fontWeight: 700
    lineHeight: 42px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Fraunces"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-lg:
    fontFamily: "Fraunces"
    fontSize: 26px
    fontWeight: 600
    lineHeight: 32px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Fraunces"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 26px
    letterSpacing: -0.15px
  title-lg:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  title-md:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.2px
  mono-md:
    fontFamily: "JetBrains Mono"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0.25px
```

## Layout & Spacing

A strict **8px grid** (with a 4px micro-step for compact badges and icon gaps) governs all spacing. Mobile screens target a `390px` viewport with `16px` horizontal gutters and `44px` minimum touch targets. On desktop (`1280px`), the main ordering interface centers within a `1024px` max-width container over the cream background, pairing a fluid chat column with a persistent `320px` right cart sidebar.

```yaml
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  3xl: 48px
```

## Elevation & Depth

Hierarchy relies on tonal contrast between the `#FAF6F0` cream canvas and `#FFFFFF` cards, reinforced by soft, warm-tinted ambient shadows (`rgba(43, 29, 20, 0.06)` and `0.12`) and subtle `1px` `#EADFD2` borders—never harsh outlines or heavy drop shadows. Sticky headers use a frosted-glass translucent white surface (`bg-surface/90 backdrop-blur-md`). Interactive cards lift gently on hover with a deeper warm shadow.

## Shapes

Generous, approachable curves define every surface: `16px`–`20px` radii for chat bubbles, dish cards, and modals; `12px` for buttons and text inputs; `24px` top corners for mobile bottom sheets; and full pills (`9999px`) for filter chips, diet/status badges, and floating cart bars.

```yaml
rounded:
  sm: 6px
  DEFAULT: 12px
  md: 12px
  lg: 16px
  xl: 20px
  2xl: 24px
  full: 9999px
```

## Motion & Micro-interaction

Interactions feel responsive and cozy—snappy enough to register immediately (`150ms` for button presses, chip toggles, and hover lifts) while sheets and modals enter with a gentle deceleration (`240ms`). Bouncing typing dots and steaming-cup loaders use smooth, understated loops; all motion respects `prefers-reduced-motion`.

```yaml
motion:
  state-change:
    duration: 150ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 240ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 160ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

Copy is warm, conversational, and concise—like a helpful barista who knows the menu inside out. Use sentence case for headings, labels, and chips, and clear verb phrases for actions ("Review & Order", "Confirm Order", "Retry Connection"). Prices always display the `₹` symbol with two decimals in summaries (`₹249.00`) or clean integers in compact pills (`₹540`). Error and empty states stay calm, explain what happened in plain English, and offer one clear next step.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Alert** → `@components/alert.html` — `alert-info`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Chip** → `@components/chip.html` — `chip-action`, `chip-input`, `chip-with-icon`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
