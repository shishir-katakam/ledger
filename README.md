# Ledger · Versioned memory for AI workflows

Capture decisions and sources, inspect changes over time and compile only the relevant current versions into a token-budgeted context file.

**Interface update 2.3** · Independent, single-host application

The memory map now places the active revision on a brighter path. Select a topic to see its history, then use **Build context** to export the matching decisions. Motion follows your device’s reduced-motion setting.

## Quick start

Use Linux x86-64 or Ubuntu under WSL2, Python 3.12 with venv, and a current browser. The first install needs access to PyPI. All model weights, vocabulary files, fonts and icons used by the default workflow are bundled. No API key or JavaScript build step is required.

From the extracted project folder run `bash start.sh` and open [the local app](http://127.0.0.1:8103). The script installs pinned dependencies into .venv and starts a demo server on loopback. Later starts verify the installed versions and reuse a matching environment without fetching packages. Demo workspaces use synthetic data, expire after one hour, and are erased at sign-out. Do not use them for anything you need to keep.

For a persistent workspace, stop the demo with Ctrl+C and run the following commands in that same folder. The username is an example. Each account gets a separate private workspace.

```bash
source .venv/bin/activate
python manage.py add shishir
python manage.py run
```

Use a unique password of at least 12 characters. Regular mode disables guest access, including previously issued guest sessions. Use a persistent account for work you need to keep.

## Try it in under a minute

1. Select **Launch region** in the Atlas map. The active decision is Mumbai. An older revision says Singapore. Choose **Time travel** and inspect the earliest saved version, then return to the present.
2. Search “How much do customers have to pay?” or “Where are files persisted?”. Use the list to inspect ranked results and choose a memory to review its source. The map pages through groups of up to 12 records on desktop and eight on phones. Dotted cross-links connect each memory to its most similar newer neighbor, which may still be weak.
3. Open **Build context**, type a task, set a token budget and select **Compile context**. Inspect matched words and similarity scores. Copy the JSON lines or save them for another model.
4. Import notes from a named source. Try “Database: PostgreSQL” and “Use Redis for caching” on separate lines. Review the extraction. Replacements start unchecked. The editor and history panel support new versions, restoration and permanent removal of all versions of a topic.
5. Use the project menu beside the logo to create another project. New projects become persistent when their first memory is saved. On phones, use **Export** in the toolbar to download a snapshot.

## How retrieval works

An account can own multiple projects. Topic keys normalize Unicode, case and whitespace. Each edit is append-only unless the user explicitly forgets the whole topic. A stale prior revision rejects the entire write batch. Time travel selects the latest revision at or before a database sequence number. A project allows 300 active topics and an account allows 5,000 total revisions. Queries scan only the selected project's current vectors.

MiniLM encodes the title and decision using a local 384-dimensional ONNX model with truncation at 256 subword tokens. Ranking combines 67% cosine similarity with 33% normalized exact keyword overlap, weighted toward title matches. Text-only matches can survive weak cosine scores. Semantic matches normally need 0.29 similarity. A single isolated result with a margin of at least 0.06 can qualify down to 0.24. With no query, results are newest first. Greedy packing adds complete JSON records and remeasures the full output with cl100k_base. Oversized records are skipped. A receiving model may use a different tokenizer. Sources and user-entered decisions are untrusted data. Review the text before use in an agent.

Import parsing supports explicit line-based decisions, not arbitrary meeting transcripts. Review and edit the proposed content. No remote model sees stored notes. Source citations are supplied by the operator and are not independently authenticated. Forget removes all live versions, including time travel visibility. Backups and downloaded files require separate deletion.

## Compare and verify

1. Choose **History** on a phone or **Time travel** on desktop. Select an earlier revision and choose **Compare**. The comparison reads the earlier and current states in one database transaction. **Export comparison** saves the sources, revision IDs and changed decisions. Forgotten topics are absent from both views.
2. Open **Build context** and compile a brief. Expand a result to see its source, sequence, similarity and matched words. The count beside each record is its standalone token cost. The meter measures the complete JSONL text including separators.
3. Choose **Save JSONL** and **Save review**. In the activated environment run `python verify_context.py context.jsonl review.json`. This offline check compares the exact file digest, ordered revision IDs, topic names, sources and token counts without starting the model server or database. The check establishes consistency between the files. It cannot prove authorship or validate the underlying claims.
4. Protect both downloads. The review includes matched terms and source details even for records skipped by the budget. Supply only the intended JSONL to a model.

Search skips context packing. Compilation measures the complete result before returning it. Snapshot history is pinned to the selected revision. Map navigation pages through the entire filtered set. On touchscreens, scroll vertically at normal zoom and zoom in to pan the map.

## API examples

Send JSON to POST /api. A first write is {"action":"write","space":"Pilot","facts":[{"title":"Database","body":"Use PostgreSQL","source":"ADR 1","category":"Engineering"}]}. To revise it, include the current revision as previous on the fact. Send {"action":"compile","space":"Pilot","query":"Where is data stored?","budget":200} and pass the brief field as quoted context. Use at with an earlier sequence number to read a snapshot. History and forget take ref, the revision identifier. The forget action requires the current revision. Use {"action":"search","query":"database","space":"Pilot"} for ranking only. Send {"action":"compare","space":"Pilot","at":SEQUENCE} to compare a saved sequence with the present.

For scripted requests, run `python manage.py token shishir` in the activated environment. Use the resulting secret only in the HTTP Authorization header as a Bearer token. Set Content-Type to application/json. Tokens expire after 24 hours. See [operations](OPERATIONS.md) for account recovery, backups and deployment.

## Verification

Run the following in the activated environment. The tests and benchmark start with disposable databases.

```bash
python -m unittest -v
python benchmark.py
python scale_check.py
python evaluate.py
python -m pip install playwright==1.62.0
python -m playwright install chromium firefox
python browser_check.py
python layout_check.py
```

Set AXE to a local axe.min.js path before running the browser check to include automated accessibility scans. Browser checks exercise the main flow at desktop and mobile widths, check layout overflow at nine widths between 320 and 1440 CSS pixels, and use reduced motion on mobile.

On a small evaluation of 20 written queries over eight active sample topics, hybrid retrieval returned the expected top result for 20/20 and the earlier keyword-only scoring rule for 11/20. The first 12 development questions informed threshold changes. Eight additional questions were evaluated afterward. These numbers describe the bundled fixture, not expected production accuracy. See evaluate.py and evidence/evaluation.json for each question. The baseline uses newest-first tie breaking.

One local run measured an authenticated hybrid retrieval and context compilation over eight active memories. With 6 concurrent clients and 80 completed scenarios, median elapsed time was 25.45 ms and the 95th percentile was 41.30 ms. These are loopback measurements after warm-up, including HTTP. They exclude network latency outside the test machine and are not a service guarantee.

### Larger workload

**Workload** · 240 memories, 8192-token context, varying queries

Each version ran three times on the same host with the order reversed for the middle pair. Each run timed 10 sequential scenarios after one warm-up. The median of the three run medians was **535.52 ms for 2.0** and **29.65 ms for 2.1**. This includes loopback HTTP and response decoding. Startup, sample creation and browser rendering are excluded. See [the measurements](evidence/scale.json) for all runs. To repeat the comparison, run the bundled scale_check.py from each version using the same dependencies and machine.

Historical 2.1 measurements are in [evidence](evidence/). See [release verification](VERIFICATION.md) for the 2.2 scope and remaining deployment checks. See [operations](OPERATIONS.md) before handling live data.
