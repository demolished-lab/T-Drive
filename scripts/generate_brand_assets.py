"""Generate T-Drive's reusable SVG brand system.

Outputs:
- docs/assets/brand: logo mark, wordmark, app icon source, hero and social cards
- docs/assets/icons: consistent feature icon family + preview sheet
- docs/assets/diagrams: workflow illustrations

The architecture diagram is generated separately by generate_architecture.py
because its edges are extracted from source imports.
"""
from __future__ import annotations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "docs" / "assets" / "brand"
ICONS = ROOT / "docs" / "assets" / "icons"
DIAGRAMS = ROOT / "docs" / "assets" / "diagrams"
for d in (BRAND, ICONS, DIAGRAMS):
    d.mkdir(parents=True, exist_ok=True)

# ---------- primitives ----------

def mark_inner(size: int = 128) -> str:
    return f'''
  <g>
    <ellipse cx="64" cy="69" rx="51" ry="18.5" transform="rotate(-18 64 69)"
             fill="none" stroke="url(#tdOrbit)" stroke-width="6.5" stroke-linecap="round" opacity="0.96"/>
    <path d="M27 26h75l-8.5 17.5H69.5V104H50.5V43.5H35z" fill="url(#tdT)"/>
    <path d="M76 26h26l-8.5 17.5H76z" fill="#67E8F9" opacity="0.72"/>
    <path d="M50.5 43.5h19V104h-19z" fill="#0B2A5B" opacity="0.16"/>
    <circle cx="106.5" cy="51.5" r="4.2" fill="#A78BFA"/>
    <circle cx="22.5" cy="85.5" r="3.6" fill="#67E8F9"/>
    <circle cx="91" cy="91" r="2.4" fill="#E0F2FE" opacity="0.9"/>
  </g>'''

MARK_SVG = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" role="img" aria-label="T-Drive logo mark">
  <defs>
    <linearGradient id="tdT" x1="31" y1="22" x2="91" y2="108" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#FFFFFF"/>
      <stop offset="0.42" stop-color="#D8F6FF"/>
      <stop offset="1" stop-color="#2EA8FF"/>
    </linearGradient>
    <linearGradient id="tdOrbit" x1="12" y1="88" x2="116" y2="42" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#67E8F9"/>
      <stop offset="0.52" stop-color="#2F8CFF"/>
      <stop offset="1" stop-color="#8B5CF6"/>
    </linearGradient>
  </defs>{mark_inner()}
</svg>
'''

WORDMARK_SVG = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 590 150" role="img" aria-label="T-Drive wordmark">
  <defs>
    <linearGradient id="wmText" x1="0" y1="20" x2="590" y2="130" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#FFFFFF"/>
      <stop offset="0.55" stop-color="#E8FBFF"/>
      <stop offset="1" stop-color="#7DD3FC"/>
    </linearGradient>
  </defs>
  <text x="4" y="108" font-family="Inter, 'Segoe UI', Arial, sans-serif" font-size="94"
        font-weight="800" letter-spacing="-4.5" fill="url(#wmText)">T-Drive</text>
</svg>
'''

ICON_SVG = f'''<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512" role="img" aria-label="T-Drive application icon">
  <defs>
    <linearGradient id="iconBg" x1="0" y1="0" x2="512" y2="512" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#071426"/>
      <stop offset="0.55" stop-color="#071B3A"/>
      <stop offset="1" stop-color="#0A1024"/>
    </linearGradient>
    <radialGradient id="iconGlow" cx="50%" cy="38%" r="65%">
      <stop offset="0" stop-color="#1D4ED8" stop-opacity="0.55"/>
      <stop offset="0.55" stop-color="#0EA5E9" stop-opacity="0.12"/>
      <stop offset="1" stop-color="#000000" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="tdT" x1="140" y1="110" x2="370" y2="410" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#FFFFFF"/>
      <stop offset="0.42" stop-color="#D8F6FF"/>
      <stop offset="1" stop-color="#2EA8FF"/>
    </linearGradient>
    <linearGradient id="tdOrbit" x1="80" y1="360" x2="430" y2="150" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#67E8F9"/>
      <stop offset="0.52" stop-color="#2F8CFF"/>
      <stop offset="1" stop-color="#8B5CF6"/>
    </linearGradient>
  </defs>
  <rect width="512" height="512" rx="112" fill="url(#iconBg)"/>
  <rect width="512" height="512" rx="112" fill="url(#iconGlow)"/>
  <g transform="translate(96 96) scale(2.5)">{mark_inner()}</g>
  <rect x="10" y="10" width="492" height="492" rx="104" fill="none" stroke="#67E8F9" stroke-opacity="0.18" stroke-width="2"/>
</svg>
'''

# ---------- hero ----------

def chip(x, y, w, text, accent="#67E8F9"):
    return f'''<g>
      <rect x="{x}" y="{y}" width="{w}" height="42" rx="21" fill="#08182E" stroke="{accent}" stroke-opacity="0.34"/>
      <circle cx="{x+22}" cy="{y+21}" r="4" fill="{accent}"/>
      <text x="{x+36}" y="{y+27}" font-family="Inter, 'Segoe UI', Arial, sans-serif" font-size="17" font-weight="650" fill="#DDF7FF">{text}</text>
    </g>'''

HERO_SVG = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="640" viewBox="0 0 1600 640" role="img" aria-label="T-Drive README hero">
  <defs>
    <linearGradient id="heroBg" x1="0" y1="0" x2="1600" y2="640" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#030816"/>
      <stop offset="0.48" stop-color="#07162E"/>
      <stop offset="1" stop-color="#080B1D"/>
    </linearGradient>
    <radialGradient id="heroCyan" cx="72%" cy="35%" r="55%">
      <stop offset="0" stop-color="#0EA5E9" stop-opacity="0.34"/>
      <stop offset="0.45" stop-color="#2563EB" stop-opacity="0.12"/>
      <stop offset="1" stop-color="#000000" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="heroViolet" cx="92%" cy="82%" r="42%">
      <stop offset="0" stop-color="#7C3AED" stop-opacity="0.24"/>
      <stop offset="1" stop-color="#000000" stop-opacity="0"/>
    </radialGradient>
    <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
      <path d="M40 0H0V40" fill="none" stroke="#7DD3FC" stroke-opacity="0.07" stroke-width="1"/>
    </pattern>
    <linearGradient id="heroLine" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#67E8F9" stop-opacity="0"/>
      <stop offset="0.5" stop-color="#67E8F9" stop-opacity="0.85"/>
      <stop offset="1" stop-color="#8B5CF6" stop-opacity="0"/>
    </linearGradient>
    <filter id="softGlow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="5" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>

  <rect width="1600" height="640" fill="url(#heroBg)"/>
  <rect width="1600" height="640" fill="url(#grid)"/>
  <rect width="1600" height="640" fill="url(#heroCyan)"/>
  <rect width="1600" height="640" fill="url(#heroViolet)"/>

  <!-- right-side infrastructure metaphor: encrypted chunks flowing into a channel -->
  <g transform="translate(930 78)" opacity="0.98">
    <path d="M40 360 C180 250 250 210 390 120" fill="none" stroke="url(#heroLine)" stroke-width="2.5" stroke-dasharray="8 12"/>
    <path d="M20 420 C210 330 330 300 560 210" fill="none" stroke="url(#heroLine)" stroke-width="2" stroke-dasharray="4 14" opacity="0.65"/>
    <g filter="url(#softGlow)">
      <rect x="330" y="72" width="250" height="390" rx="28" fill="#07182F" stroke="#38BDF8" stroke-opacity="0.34" stroke-width="1.5"/>
      <rect x="354" y="102" width="202" height="54" rx="14" fill="#0B2547" stroke="#67E8F9" stroke-opacity="0.28"/>
      <circle cx="382" cy="129" r="8" fill="#22C55E"/>
      <rect x="402" y="121" width="112" height="8" rx="4" fill="#BDEFFF" opacity="0.75"/>
      <rect x="402" y="136" width="72" height="7" rx="3.5" fill="#5B7BA6"/>
      <rect x="354" y="174" width="202" height="54" rx="14" fill="#0A1F3E" stroke="#3B82F6" stroke-opacity="0.25"/>
      <circle cx="382" cy="201" r="8" fill="#38BDF8"/>
      <rect x="402" y="193" width="132" height="8" rx="4" fill="#BDEFFF" opacity="0.62"/>
      <rect x="402" y="208" width="88" height="7" rx="3.5" fill="#5B7BA6"/>
      <rect x="354" y="246" width="202" height="54" rx="14" fill="#0A1B38" stroke="#8B5CF6" stroke-opacity="0.28"/>
      <circle cx="382" cy="273" r="8" fill="#A78BFA"/>
      <rect x="402" y="265" width="120" height="8" rx="4" fill="#DDD6FE" opacity="0.7"/>
      <rect x="402" y="280" width="96" height="7" rx="3.5" fill="#5B7BA6"/>
      <rect x="354" y="330" width="202" height="92" rx="18" fill="#061225" stroke="#67E8F9" stroke-opacity="0.22"/>
      <text x="378" y="365" font-family="Inter, Segoe UI, Arial" font-size="15" font-weight="700" fill="#8DEFFF">WATCHDOG</text>
      <rect x="378" y="382" width="154" height="8" rx="4" fill="#123056"/>
      <rect x="378" y="382" width="118" height="8" rx="4" fill="#22D3EE"/>
      <text x="378" y="410" font-family="Inter, Segoe UI, Arial" font-size="13" fill="#9DB8D8">headroom · rate limits · repair</text>
    </g>
    <g>
      <rect x="20" y="250" width="126" height="78" rx="18" fill="#081A33" stroke="#67E8F9" stroke-opacity="0.42"/>
      <path d="M52 286h62M52 302h42" stroke="#BFF6FF" stroke-width="5" stroke-linecap="round"/>
      <rect x="72" y="150" width="126" height="78" rx="18" fill="#0A1D3D" stroke="#3B82F6" stroke-opacity="0.42"/>
      <path d="M104 186h62M104 202h42" stroke="#BFF6FF" stroke-width="5" stroke-linecap="round"/>
      <rect x="150" y="330" width="126" height="78" rx="18" fill="#101A3D" stroke="#A78BFA" stroke-opacity="0.42"/>
      <path d="M182 366h62M182 382h42" stroke="#E9D5FF" stroke-width="5" stroke-linecap="round"/>
    </g>
  </g>

  <!-- left identity and copy -->
  <g transform="translate(76 70)">
    <rect x="0" y="0" width="286" height="38" rx="19" fill="#07182E" stroke="#22D3EE" stroke-opacity="0.32"/>
    <circle cx="22" cy="19" r="5" fill="#22D3EE"/>
    <text x="38" y="25" font-family="Inter, Segoe UI, Arial" font-size="15" font-weight="750" letter-spacing="1.8" fill="#A5F3FC">TELEGRAM-BACKED VIRTUAL DRIVE</text>

    <g transform="translate(0 62)">
      <g transform="scale(0.72)"><defs>
        <linearGradient id="tdT" x1="31" y1="22" x2="91" y2="108" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#2EA8FF"/></linearGradient>
        <linearGradient id="tdOrbit" x1="12" y1="88" x2="116" y2="42" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#67E8F9"/><stop offset="0.52" stop-color="#2F8CFF"/><stop offset="1" stop-color="#8B5CF6"/></linearGradient>
      </defs>{mark_inner()}</g>
      <text x="112" y="82" font-family="Inter, 'Segoe UI', Arial, sans-serif" font-size="82" font-weight="850" letter-spacing="-4" fill="#F4FCFF">T-Drive</text>
    </g>

    <text x="4" y="210" font-family="Inter, Segoe UI, Arial" font-size="34" font-weight="700" fill="#DDF7FF">A normal drive letter. A cloud-scale backend.</text>
    <text x="4" y="250" font-family="Inter, Segoe UI, Arial" font-size="21" fill="#9DB8D8">Files are chunked, AES-256-GCM encrypted, fetched on demand,</text>
    <text x="4" y="280" font-family="Inter, Segoe UI, Arial" font-size="21" fill="#9DB8D8">and protected by an honest local-space and rate-limit watchdog.</text>

    {chip(4, 318, 238, "1 PB virtual capacity")}
    {chip(258, 318, 286, "Adaptive 2 GB / 4 GB chunks", "#38BDF8")}
    {chip(558, 318, 238, "FloodWait autopilot", "#A78BFA")}
    {chip(4, 374, 252, "Chunk + file dedupe", "#38BDF8")}
    {chip(270, 374, 270, "Integrity audit &amp; repair", "#22C55E")}
    {chip(554, 374, 242, "One-click Windows start", "#67E8F9")}
  </g>

  <!-- truthful architecture strip -->
  <g transform="translate(80 548)">
    <rect x="0" y="-28" width="1440" height="72" rx="20" fill="#04101F" fill-opacity="0.78" stroke="#38BDF8" stroke-opacity="0.18"/>
    <g font-family="Inter, Segoe UI, Arial" font-size="16" font-weight="700" fill="#DDF7FF">
      <text x="34" y="15">Windows / Explorer</text>
      <text x="250" y="15">WinFsp · VFS</text>
      <text x="452" y="15">Chunk Store</text>
      <text x="640" y="15">Encrypt · Dedupe · Verify</text>
      <text x="930" y="15">Telegram channel</text>
      <text x="1180" y="15">Observer watchdog</text>
    </g>
    <g stroke="#38BDF8" stroke-opacity="0.55" stroke-width="2">
      <path d="M190 8h42"/><path d="M382 8h42"/><path d="M574 8h42"/><path d="M850 8h58"/><path d="M1100 8h58"/>
    </g>
    <g fill="#67E8F9"><circle cx="232" cy="8" r="4"/><circle cx="424" cy="8" r="4"/><circle cx="616" cy="8" r="4"/><circle cx="908" cy="8" r="4"/><circle cx="1158" cy="8" r="4"/></g>
  </g>
</svg>
'''

SOCIAL_SVG = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="640" viewBox="0 0 1280 640" role="img" aria-label="T-Drive social preview">
  <defs>
    <linearGradient id="socialBg" x1="0" y1="0" x2="1280" y2="640" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#030816"/><stop offset="0.55" stop-color="#081A36"/><stop offset="1" stop-color="#0B0B22"/>
    </linearGradient>
    <radialGradient id="socialGlow" cx="78%" cy="38%" r="55%">
      <stop offset="0" stop-color="#0EA5E9" stop-opacity="0.38"/><stop offset="1" stop-color="#000" stop-opacity="0"/>
    </radialGradient>
    <pattern id="socialGrid" width="36" height="36" patternUnits="userSpaceOnUse"><path d="M36 0H0V36" fill="none" stroke="#7DD3FC" stroke-opacity="0.07"/></pattern>
    <linearGradient id="tdT" x1="31" y1="22" x2="91" y2="108" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#2EA8FF"/></linearGradient>
    <linearGradient id="tdOrbit" x1="12" y1="88" x2="116" y2="42" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#67E8F9"/><stop offset=".52" stop-color="#2F8CFF"/><stop offset="1" stop-color="#8B5CF6"/></linearGradient>
  </defs>
  <rect width="1280" height="640" fill="url(#socialBg)"/>
  <rect width="1280" height="640" fill="url(#socialGrid)"/>
  <rect width="1280" height="640" fill="url(#socialGlow)"/>
  <g transform="translate(820 118) scale(3.25)">{mark_inner()}</g>
  <g transform="translate(82 92)">
    <rect width="250" height="36" rx="18" fill="#07182E" stroke="#22D3EE" stroke-opacity=".35"/>
    <text x="18" y="24" font-family="Inter, Segoe UI, Arial" font-size="14" font-weight="800" letter-spacing="1.6" fill="#A5F3FC">TELEGRAM VIRTUAL DRIVE</text>
    <text y="142" font-family="Inter, Segoe UI, Arial" font-size="92" font-weight="850" letter-spacing="-4" fill="#F5FCFF">T-Drive</text>
    <text y="202" font-family="Inter, Segoe UI, Arial" font-size="34" font-weight="700" fill="#DDF7FF">Store more. Keep it encrypted.</text>
    <text y="244" font-family="Inter, Segoe UI, Arial" font-size="22" fill="#9DB8D8">Chunked Telegram storage with an honest watchdog,</text>
    <text y="276" font-family="Inter, Segoe UI, Arial" font-size="22" fill="#9DB8D8">adaptive splitting, dedupe and integrity repair.</text>
    <g transform="translate(0 330)" font-family="Inter, Segoe UI, Arial" font-size="18" font-weight="700">
      <rect width="190" height="46" rx="23" fill="#08182E" stroke="#67E8F9" stroke-opacity=".35"/><text x="24" y="30" fill="#CFFAFE">1 PB display</text>
      <rect x="206" width="230" height="46" rx="23" fill="#08182E" stroke="#38BDF8" stroke-opacity=".35"/><text x="230" y="30" fill="#DDF7FF">AES-256-GCM</text>
      <rect x="452" width="230" height="46" rx="23" fill="#08182E" stroke="#A78BFA" stroke-opacity=".35"/><text x="476" y="30" fill="#EDE9FE">Watchdog protected</text>
    </g>
  </g>
  <text x="82" y="586" font-family="Inter, Segoe UI, Arial" font-size="16" fill="#6F8DB5">The 1 PB figure is a virtual capacity display, not a Telegram storage quota.</text>
</svg>
'''

# ---------- icons ----------

ICONS_DATA = {
"drive": '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M7 9h.01M7 15h.01"/><path d="M11 9h6M11 15h6"/>',
"encryption": '<rect x="5" y="10" width="14" height="10" rx="2.5"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/><path d="M12 14v3"/>',
"chunk-split": '<rect x="3" y="4" width="7" height="6" rx="1.5"/><rect x="14" y="4" width="7" height="6" rx="1.5"/><rect x="8.5" y="14" width="7" height="6" rx="1.5"/><path d="M6.5 10v2.5a2 2 0 0 0 2 2h.5M17.5 10v2.5a2 2 0 0 1-2 2h-.5"/>',
"watchdog": '<path d="M3 12h4l2-6 4 12 2-6h6"/>',
"rate-limit": '<path d="M5 19a8 8 0 1 1 14 0"/><path d="M12 13l4-4"/><path d="M4 21h16"/>',
"dedupe": '<rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
"integrity-repair": '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/><path d="M9 12l2 2 4-4"/>',
"phone-setup": '<rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 18h2"/>',
"streaming": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
"terminal": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 9l3 3-3 3M13 15h4"/>',
"dashboard": '<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="5" rx="2"/><rect x="13" y="10" width="8" height="11" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/>',
"network-nodes": '<circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="19" r="2.5"/><circle cx="19" cy="19" r="2.5"/><path d="M12 7.5v4M12 11.5L6.5 17M12 11.5l5.5 5.5"/>',
"cloud-channel": '<path d="M7 18h10a4 4 0 0 0 .8-7.9A6 6 0 0 0 6.2 8.5 4.8 4.8 0 0 0 7 18z"/><path d="M10 13l2 2 3-4"/>',
"backup-database": '<ellipse cx="12" cy="5" rx="7" ry="3"/><path d="M5 5v6c0 1.7 3.1 3 7 3s7-1.3 7-3V5"/><path d="M5 11v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/>',
}

def icon_svg(inner: str) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#67E8F9" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" role="img">
  {inner}
</svg>
'''

for name, inner in ICONS_DATA.items():
    (ICONS / f"{name}.svg").write_text(icon_svg(inner), encoding="utf-8")

# icon preview sheet
cells = []
for i, (name, inner) in enumerate(ICONS_DATA.items()):
    col, row = i % 5, i // 5
    x, y = 40 + col * 250, 40 + row * 150
    cells.append(f'''<g transform="translate({x},{y})">
      <rect width="220" height="118" rx="20" fill="#07182E" stroke="#38BDF8" stroke-opacity="0.18"/>
      <g transform="translate(22 24) scale(2.2)">{inner}</g>
      <text x="82" y="48" font-family="Inter, Segoe UI, Arial" font-size="17" font-weight="750" fill="#E0F7FF">{name.replace('-', ' ')}</text>
      <text x="82" y="72" font-family="Inter, Segoe UI, Arial" font-size="12.5" fill="#7F9CBE">implemented feature</text>
    </g>''')
ICON_SHEET = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1330" height="{40 + ((len(ICONS_DATA)+4)//5)*150}" viewBox="0 0 1330 {40 + ((len(ICONS_DATA)+4)//5)*150}">
<rect width="100%" height="100%" fill="#040B18"/>
{''.join(cells)}
</svg>'''
(ICONS / "icon-family-preview.svg").write_text(ICON_SHEET, encoding="utf-8")

# ---------- workflow diagrams ----------

def workflow(filename: str, title: str, subtitle: str, steps: list[tuple[str,str]], note: str = ""):
    w, h = 1440, 560
    n = len(steps)
    box_w = 210 if n <= 6 else 185
    gap = (w - 120 - n * box_w) / max(1, n - 1)
    boxes = []
    for i, (head, body) in enumerate(steps):
        x = 60 + i * (box_w + gap)
        y = 210
        boxes.append(f'''
        <g>
          <rect x="{x}" y="{y}" width="{box_w}" height="150" rx="22" fill="#07182E" stroke="#38BDF8" stroke-opacity="0.32"/>
          <circle cx="{x+34}" cy="{y+36}" r="18" fill="#0B2A52" stroke="#67E8F9" stroke-opacity="0.55"/>
          <text x="{x+34}" y="{y+43}" text-anchor="middle" font-family="Inter, Segoe UI, Arial" font-size="18" font-weight="800" fill="#A5F3FC">{i+1}</text>
          <text x="{x+22}" y="{y+82}" font-family="Inter, Segoe UI, Arial" font-size="18" font-weight="800" fill="#E8FBFF">{head}</text>
          <text x="{x+22}" y="{y+110}" font-family="Inter, Segoe UI, Arial" font-size="13.5" fill="#91AED2">{body}</text>
        </g>''')
        if i < n - 1:
            ax = x + box_w + 8
            boxes.append(f'<path d="M{ax} {y+75} h{max(10,gap-16)}" stroke="#67E8F9" stroke-width="2.5" stroke-linecap="round"/><path d="M{ax+max(10,gap-16)-7} {y+68} l9 7 -9 7" fill="none" stroke="#67E8F9" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>')
    note_svg = f'<rect x="60" y="430" width="1320" height="72" rx="18" fill="#08182E" stroke="#A78BFA" stroke-opacity="0.28"/><text x="86" y="462" font-family="Inter, Segoe UI, Arial" font-size="16" font-weight="700" fill="#DDD6FE">Safety note</text><text x="86" y="486" font-family="Inter, Segoe UI, Arial" font-size="15" fill="#B8C9E2">{note}</text>' if note else ''
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{title}">
  <defs><linearGradient id="wfBg" x1="0" y1="0" x2="{w}" y2="{h}"><stop offset="0" stop-color="#030816"/><stop offset="1" stop-color="#08142B"/></linearGradient>
  <pattern id="wfGrid" width="36" height="36" patternUnits="userSpaceOnUse"><path d="M36 0H0V36" fill="none" stroke="#7DD3FC" stroke-opacity="0.06"/></pattern></defs>
  <rect width="{w}" height="{h}" fill="url(#wfBg)"/><rect width="{w}" height="{h}" fill="url(#wfGrid)"/>
  <text x="60" y="82" font-family="Inter, Segoe UI, Arial" font-size="38" font-weight="850" letter-spacing="-1" fill="#F2FCFF">{title}</text>
  <text x="60" y="118" font-family="Inter, Segoe UI, Arial" font-size="19" fill="#91AED2">{subtitle}</text>
  {''.join(boxes)}
  {note_svg}
</svg>'''
    (DIAGRAMS / filename).write_text(svg, encoding="utf-8")

workflow("upload-workflow.svg", "Write-to-Telegram upload path",
         "Normal file saves are staged or streamed, chunked, protected, journaled and committed as encrypted manifests.",
         [("Write", "Explorer/app writes to T:"), ("VFS", "WinFsp maps file ops"), ("Chunk", "Adaptive 4–16 MiB blocks"),
          ("Protect", "AES-GCM + SHA-256"), ("Dedupe", "Whole-file/chunk hashes"), ("Telegram", "Private channel documents"),
          ("Manifest", "Append-only revision")],
         "The observer can pause before unsafe disk/quota conditions; completed chunks are journaled for resume.")

workflow("read-workflow.svg", "On-demand read and repair path",
         "Range reads fetch only needed chunks, verify them, decrypt in memory and cache verified bytes.",
         [("Open/read", "Application requests range"), ("Manifest", "Current revision lookup"), ("Cache", "Verified chunk cache"),
          ("Telegram", "Fetch missing chunk"), ("Verify", "SHA-256 + GCM tag"), ("Decrypt", "Per-chunk AAD"),
          ("Return", "Range bytes to app")],
         "A failed chunk is dropped and retried; tdrive verify can roll a file back to an intact revision.")

workflow("watchdog-workflow.svg", "Observer control loop",
         "The watchdog samples real local, cache, queue, quota and rate-limit state every two seconds by default.",
         [("Sample", "Disk/cache/queue/remote"), ("Evaluate", "Headroom/quota/FloodWait"), ("Evict", "Clear unpinned cache"),
          ("Pace", "Adaptive request delay"), ("Pause", "Persist visible reason"), ("Resume", "When safe window returns")],
         "Manual pause is never overridden by the watchdog. The 1 PB Explorer figure remains a display setting.")

workflow("onboarding-workflow.svg", "First-run setup path",
         "End users provide their own Telegram app credentials and phone sign-in; no distributor app is shared.",
         [("Install", "Python + FUSE/WinFsp"), ("Credentials", "User's own api_id/hash"), ("Phone", "Telegram code sign-in"),
          ("Channel", "Private storage channel"), ("Key", "Local AES key + recovery"), ("Mount", "One-click T: drive")],
         "The WinFsp MSI is SHA-256 verified before elevation; Telegram session and key files stay on the device.")

# ---------- write brand files ----------
(BRAND / "t-drive-mark.svg").write_text(MARK_SVG, encoding="utf-8")
(BRAND / "t-drive-wordmark.svg").write_text(WORDMARK_SVG, encoding="utf-8")
(BRAND / "t-drive-icon.svg").write_text(ICON_SVG, encoding="utf-8")
(BRAND / "hero.svg").write_text(HERO_SVG, encoding="utf-8")
(BRAND / "social-card.svg").write_text(SOCIAL_SVG, encoding="utf-8")
print("brand assets generated:", len(list(BRAND.glob('*'))), "brand,", len(list(ICONS.glob('*.svg'))), "icons,", len(list(DIAGRAMS.glob('*.svg'))), "diagrams")
