# Diagram sources

Diagrams are authored in HTML/CSS + inline SVG (`*.html`, shared `style.css`) and
rendered to PNG with headless Chrome. To regenerate after editing:

```powershell
$chrome = "C:\Program Files\Google\Chrome\Application\chrome.exe"
$base = (Resolve-Path "..").Path
& $chrome --headless=new --disable-gpu --force-device-scale-factor=2 `
  --window-size=1440,900 --default-background-color=FFFFFFFF `
  --screenshot="$base\01-system-overview.png" "file:///$base/src/architecture.html"
# repeat for sequence.html (1440x600) and pluggability.html (1380x560)
```

Any modern headless browser works; only the window size differs per diagram.
