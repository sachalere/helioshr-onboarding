---
name: regenerate-diagrams
description: Edit and re-render the architecture diagrams. Diagrams are hand-authored HTML/CSS+SVG in docs/diagrams/src/ and rendered to PNG with headless Chrome. Use when asked to update, fix, or regenerate any architecture diagram.
---

# Regenerate architecture diagrams

Diagrams are authored as HTML (`docs/diagrams/src/*.html`) sharing `style.css`, then
rendered to PNG in `docs/diagrams/`. `docs/architecture.md` embeds the PNGs.

## Sources → outputs
| Source (`docs/diagrams/src/`) | Output (`docs/diagrams/`) | Window size |
|---|---|---|
| `architecture.html`  | `01-system-overview.png`       | 1440 x 900 |
| `sequence.html`      | `02-provisioning-sequence.png` | 1440 x 600 |
| `pluggability.html`  | `03-pluggability.png`          | 1380 x 560 |

The window size must match the canvas `width`/`height` in each file's root `.canvas` div.

## Render (headless Chrome, deviceScaleFactor 2 for crisp output)
```powershell
$chrome = "C:\Program Files\Google\Chrome\Application\chrome.exe"
$base = "C:/Users/Shivaling/Workspace/Azilen/docs/diagrams"
$tmp = "$env:TEMP\chrome-diag-$(Get-Random)"
& $chrome --headless=new --disable-gpu --no-first-run --user-data-dir="$tmp" `
  --force-device-scale-factor=2 --window-size=1440,900 --default-background-color=FFFFFFFF `
  --virtual-time-budget=3000 --screenshot="$base/01-system-overview.png" "file:///$base/src/architecture.html"
Remove-Item $tmp -Recurse -Force
```
Repeat per file with its window size. Any modern headless browser works.

## Authoring conventions (in style.css)
- Nodes are absolutely-positioned `.node` divs; wires are an SVG overlay (`.wires`) using
  the same pixel coordinates. Labels are `.lbl` divs.
- Category classes: `.agent` (purple), `.gov` (amber), `.engine` (blue), `.ingress` (teal),
  `.mcp`, `.target` (green), `.store`. Badges are **in-flow** chips (first line) — do NOT make
  them `position:absolute` (that caused title overlap previously).
- Keep colors consistent with the legend and aligned to the code's components.

## After rendering
Read the PNG back to verify layout (no overlaps, wires don't cross boxes), then commit the
`src/` change + the regenerated PNG together.
