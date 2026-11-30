#!/bin/sh
# Downloads new submissions into worker/results/ (gitignored: they are private).
cd "$(dirname "$0")" && mkdir -p results
for k in $(bunx wrangler kv key list --binding RESULTS --remote | jq -r '.[].name'); do
  [ -f "results/$k.json" ] || { bunx wrangler kv key get "$k" --binding RESULTS --remote --text > "results/$k.json" && echo "new: results/$k.json"; }
done
