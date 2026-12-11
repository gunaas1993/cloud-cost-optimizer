#!/usr/bin/env bash
# Build the deck (task T9.3): render the Mermaid diagrams to PNG, then export deck.md to
# deck.pdf and deck.pptx with Marp. Needs Node.js and a Chrome or Chromium browser.
# The diagrams in diagrams/ are copied from specs/02-design.md, the source of truth.
#
# Usage: docs/deck/build.sh
# Optional: MERMAID_BROWSER, the browser binary for the Mermaid renderer (default:
# Google Chrome on macOS). Marp finds a browser by itself.
set -euo pipefail

cd "$(dirname "$0")"
MERMAID_BROWSER="${MERMAID_BROWSER:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
puppeteer_config=$(mktemp)
trap 'rm -f "$puppeteer_config"' EXIT
printf '{"executablePath": "%s", "args": ["--no-sandbox"]}' "$MERMAID_BROWSER" > "$puppeteer_config"

for source in diagrams/*.mmd; do
  name=$(basename "$source" .mmd)
  PUPPETEER_SKIP_DOWNLOAD=1 npx -y @mermaid-js/mermaid-cli@11 -q -i "$source" -o "img/${name}.png" \
    -p "$puppeteer_config" -t neutral -b white -s 2 -w 1600
done

for format in pdf pptx; do
  npx -y @marp-team/marp-cli@4 deck.md --no-stdin --html --allow-local-files "--${format}" -o "deck.${format}"
done
echo "deck: wrote deck.pdf and deck.pptx"
