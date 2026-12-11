#!/usr/bin/env bash
# Build the deck (task T9.3): render the Mermaid diagrams to PNG, then export deck.md with Marp to
#   index.html  the slides for GitHub Pages, with the demo video playable on its slide;
#   deck.pdf    the same slides, with the video's poster linked to the video;
#   deck.pptx   the same, with the video embedded in its slide.
# Needs Node.js, uv, and a Chrome or Chromium browser. The diagrams in diagrams/ are copied from
# specs/02-design.md, the source of truth. The video comes from scripts/demo/record_demo.py.
#
# Usage: docs/deck/build.sh
# Optional: MERMAID_BROWSER, the browser binary for the Mermaid renderer (default:
# Google Chrome on macOS). Marp finds a browser by itself.
set -euo pipefail

cd "$(dirname "$0")"
VIDEO_URL="https://gunaas1993.github.io/cloud-cost-optimizer/deck/media/cco-demo.mp4"
MERMAID_BROWSER="${MERMAID_BROWSER:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
puppeteer_config=$(mktemp)
print_deck="deck.print.md"  # next to deck.md, so relative image paths still resolve
trap 'rm -f "$puppeteer_config" "$print_deck"' EXIT
printf '{"executablePath": "%s", "args": ["--no-sandbox"]}' "$MERMAID_BROWSER" > "$puppeteer_config"

for source in diagrams/*.mmd; do
  name=$(basename "$source" .mmd)
  PUPPETEER_SKIP_DOWNLOAD=1 npx -y @mermaid-js/mermaid-cli@11 -q -i "$source" -o "img/${name}.png" \
    -p "$puppeteer_config" -t neutral -b white -s 2 -w 1600
done

marp() { npx -y @marp-team/marp-cli@4 --no-stdin --html --allow-local-files "$@"; }

marp deck.md -o index.html

# PDF and PowerPoint cannot play an HTML video: show its poster, linked to the video.
sed -E "s#^<video .*</video>\$#[![w:900](media/cco-demo-poster.jpg)](${VIDEO_URL})#" deck.md > "$print_deck"
grep -q "media/cco-demo-poster.jpg)](" "$print_deck" || { echo "deck: no video line to replace" >&2; exit 1; }
marp "$print_deck" --pdf -o deck.pdf
marp "$print_deck" --pptx -o deck.pptx

# Embed the video in its PowerPoint slide, over the poster.
uv run --quiet --with python-pptx python - <<'EOF'
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu

deck = Path("deck.md").read_text().split("\n---\n")[1:]  # [0] is the front matter
index = next(i for i, slide in enumerate(deck) if "<video " in slide)
pptx = Presentation("deck.pptx")
width = int(pptx.slide_width * 0.7)
height = width * 9 // 16
left = (pptx.slide_width - width) // 2
top = int(pptx.slide_height * 0.19)
pptx.slides[index].shapes.add_movie(
    "media/cco-demo.mp4", Emu(left), Emu(top), Emu(width), Emu(height),
    poster_frame_image="media/cco-demo-poster.jpg", mime_type="video/mp4",
)
pptx.save("deck.pptx")
print(f"deck: embedded the video in slide {index + 1}")
EOF
echo "deck: wrote index.html, deck.pdf, and deck.pptx"
