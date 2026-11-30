#!/bin/sh
# Downloads new submissions into worker/results/ (gitignored: they are private).
cd "$(dirname "$0")" && mkdir -p results
for k in $(bunx wrangler kv key list --binding RESULTS --remote | jq -r '.[].name'); do
  [ -f "results/$k.md" ] || { bunx wrangler kv key get "$k" --binding RESULTS --remote --text > "results/$k.md" && echo "new: results/$k.md"; }
done
