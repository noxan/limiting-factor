#!/bin/sh
# Downloads all submissions into worker/results/ (gitignored: they are private). Later uploads replace earlier ones.
cd "$(dirname "$0")" && mkdir -p results
for k in $(bunx wrangler kv key list --binding RESULTS --remote | jq -r '.[].name'); do
  bunx wrangler kv key get "$k" --binding RESULTS --remote --text > "results/$k.json" && echo "results/$k.json"
done
