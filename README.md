# KnowGraph • Study Partner

A Mac-hosted study companion for Vietnamese and English. Search verified editions, explore a phrase in context, or compare suggested passages in English, Vietnamese and Simplified Chinese. A proposed link can cover only part of a source. It cannot establish translation equivalence.

## Start on this Mac

From this checkout, run `./study web` and open [Study Partner](http://127.0.0.1:8787). The local Mac owner can resume conversations, search history, save passages and review records. Choose **Tra cứu** for passages without conversational inference or **Trò chuyện** to reflect on the evidence. Use **Tuỳ chọn** to include other languages on the next turn. The [browser guide](wiki/product-ui.md) covers corrections, saved reflections, source locators and trace review. For terminal use, run `./study cli --passages-only`.

The launcher uses the existing local runtime and this Mac's oMLX settings. It enables offline model flags for that process only. The default web command listens on IPv4 loopback with no public gateway. Other local processes are inside its trust boundary. Stop the foreground process with Control-C.

When studying *Zhuan Falun*, select **Chuyển Pháp Luân** under **Phạm vi** or start `./study cli --work zhuan-falun`. The [retrieval comparison](wiki/benchmark.md#interactive-replay) recovered more known passages with this filter. Choose **Mọi tác phẩm** (**All works**) or `--work all` to search across the collection. The default **Tự động** (**Auto**) limits search to that book when the question names it, otherwise it searches all works. Each reply shows the scope used. Changing scope leaves your question intact.

Run from the checkout. The existing knowledge-base Python 3.11 environment stays unchanged. FastAPI lives in an ignored local overlay. The default private data directory is outside Git.

```sh
umask 077
export KNOWGRAPH_HOME="$HOME/Documents/Study/knowgraph-data"
export PYTHONPATH="$PWD/.venv/site-packages"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
python_path="$PWD/../knowledge-base/.venv/bin/python"
"$python_path" -m knowgraph.cli --passages-only
```

Try `Đọc lại 心性` or `So sánh 善 và 忍`. Use `/quit` to end a CLI session. The [context index](wiki/contextual.md) serves the browser's original passage profile when installed. The [frozen probe comparison](wiki/context-eval.md) kept the original boundaries as the default. CLI or fallback clients using embedded Qdrant can contend for its writer lock.

```sh
"$python_path" -m knowgraph.cli --lang en
"$python_path" -m knowgraph.web --port 8787
```

## Optional invited testing

The [access plan](wiki/access.md) describes a separate, disabled-by-default Google and Cloudflare Access deployment. A phone cannot open the Mac's loopback address. Live remote access requires a controlled hostname, verified Access and identity settings, an authenticated tunnel and explicit invitations. No public endpoint is provisioned by the local command. Browser installation requires a supported secure context and an active connection.

Invited testers share the source corpus. Each tester has a separate study history and must consent before using the workspace. The local owner can review all consenting test data for product improvement, including saved reflections, profiles and notes. The application retains detailed traces for 30 days. Revocation stops dashboard review. Deletion is separate. The [service guide](wiki/product-backend.md) describes the storage boundaries.

Enter private questions interactively. `--once` exposes its argument in command history. Turns are saved locally. Open **Sổ tay** or **Notebook** for pending questions, dated notes and proposed changes. Manual consolidation creates Git history under `$KNOWGRAPH_HOME/personal/state`. Review each protected diff. In the CLI use `/questions`, `/answer ID TEXT`, `/consolidate`, `/history`, `/proposals`, `/approve ID` and `/reject ID`.

## Reproduce the runtime

To restore the overlay on this host, use the same Python and uv. Installation may require package downloads.

```sh
uv pip install --target .venv/site-packages --python "$python_path" --no-deps fastapi==0.168.4
"$python_path" -m pytest -q
```

For a separate installation, use `uv venv --python 3.11 .venv/standalone` and `uv pip install --python .venv/standalone/bin/python '.[test]'`. Unset the overlay `PYTHONPATH` for that installation. The package contains code and browser assets. Supply authorized local data, Git, model weights and the following runtime separately.

- **Search.** Use the reviewed sibling registry under `../knowledge-base/data`. For hybrid retrieval, cache `google/embeddinggemma-2` revision `914f7f89142e33e77833254d9c9b90c3cef7303b` locally. Build into a fresh `KNOWGRAPH_INDEX_DIR` when testing a new source set. Run `"$python_path" -m knowgraph.ingest --collection study_partner` and repeat with `demo`. Add `--lexical-only` to skip vector creation. Run `"$python_path" -m knowgraph.ingest --audit` to check source integrity. A downloaded archive file needs review before it qualifies for search.
- **Graph.** Run `"$python_path" -m knowgraph.seed --collection study_partner` and repeat for `demo`. The graph stores inferred reading neighbors and two evidence references per pair. Repeat seeding adds no duplicate evidence. Use a separate home for a changed corpus.
- **Model.** This checkout expects [Goose 1.64.0 for Apple silicon](https://github.com/aaif-goose/goose/releases/tag/v1.64.0), macOS `sandbox-exec`, and local oMLX at `127.0.0.1:8000` serving `Qwen4-35B-A3B-oQ8e-BF16-PLE-BF16-MTP`. The relay reads the local oMLX key from settings or `OMLX_API_KEY`. Keep secrets outside the repo. Without the verified binary or provider, only checked passages or abstention are available.

For a **fresh** tools directory, verify before extracting the pinned binary.

```sh
(
  set -eu
  mkdir -p "$KNOWGRAPH_HOME/tools"
  cd "$KNOWGRAPH_HOME/tools"
  test ! -e goose
  curl -fL --proto '=https' --proto-redir '=https' -o goose-1.64.0.tar.gz \
    https://github.com/aaif-goose/goose/releases/download/v1.64.0/goose-aarch64-apple-darwin.tar.gz
  echo 'ac65eeffd92a30e0efe35bcf49455ca62335d3e3b4c0e599ed985c4ee1889568  goose-1.64.0.tar.gz' | shasum -a 256 -c -
  tar -xzf goose-1.64.0.tar.gz ./goose
  echo '335445e56fb3a4a50f8e6016d3523b180cae8ac2644b081059fec3704990d5f4  goose' | shasum -a 256 -c -
  chmod 700 goose
)
```

## Summarize turn timing privately

After a study session, run this command from the checkout. It reads the local metrics file in append order and prints only aggregate counts, retries and nearest-rank p50 and p95 durations. Session IDs and input rows stay out of the report.

```sh
../knowledge-base/.venv/bin/python -B -m knowgraph.timing \
  < "${KNOWGRAPH_HOME:-$HOME/Documents/Study/knowgraph-data}/metrics/turns.jsonl"
```

`cold` groups the first turn with a model attempt in each session. `warm` groups subsequent attempted turns. These labels describe order only. Model load state is unknown. Turns without a model attempt are counted separately. Timings include retrieval, retries and verification through the buffered response, before storage and display. `ttft_seconds` remains `null` because time to first token is unmeasured. Keep the raw file private.

## Local tools and verification

Use [the engineering instructions](AGENTS.md) for the host checkpoint skill, project wiki and promoted subagent MCP. The following server is a separate **study data** interface. Supply this command to a trusted local stdio client on this Mac. The command runs in the foreground and waits for protocol messages.

```sh
cd "$HOME/Documents/Work/tools/knowgraph"
env -i HOME="$HOME" PATH=/usr/bin:/bin KNOWGRAPH_HOME="$HOME/Documents/Study/knowgraph-data" \
  "$PWD/../knowledge-base/.venv/bin/python" -B -s -m knowgraph.mcp_server
```

Smoke-test with `search(query="sundial", collection="demo")`, then `read_chunk(passage_id="demo-1", collection="demo")`. The six read tools are `search`, `read_chunk`, `get_chapter`, `subgraph_around`, `evidence_for` and `find_gaps`. Personal history is excluded by default. Enable `KNOWGRAPH_PRIVATE_HISTORY=1` only for a trusted local client. Never connect study data to remote workers. Goose itself has no MCP tools.

CLI, web and MCP entry points set offline model flags and reject non-loopback Python socket destinations. An independent Python audit hook saw no outbound attempts during a fresh MCP demo run and a synthetic local Goose trial after a model-import fix. These checks cannot establish system-wide network isolation. Archive acquisition is separate and requires explicit online mode.

See [partner behavior and timing](wiki/partner.md), [delivery gates](wiki/plan.md) and [project status](wiki/active-work.md). Private study trials remain outstanding.
