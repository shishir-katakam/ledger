const colors = {
  Product: "#9fc6ff",
  Engineering: "#b8a6ff",
  Design: "#ffa6c0",
  Operations: "#a3edbb",
  Personal: "#ffcc80",
};
const icons = {
  Product: "box",
  Engineering: "code-xml",
  Design: "palette",
  Operations: "globe",
  Personal: "user",
};
const cats = Object.keys(colors);
let state,
  space = "Atlas",
  at = 0,
  category = "",
  selected = "",
  mapView = true,
  results = null,
  epoch = 0,
  inspection = 0,
  debounce;
let scale = 1,
  dx = 0,
  dy = 0,
  drag = null;
const get = () => lookup.get(selected);
const showDate = (t) =>
  new Date(t).toLocaleDateString("en-US", { day: "numeric", month: "short", year: "numeric" });
const options = (k) =>
  cats.map((c) => `<option ${k === c ? "selected" : ""}>${c}</option>`).join("");
const chip = (k) =>
  `<span class="category" style="--cat:${colors[k]}"><i class="dot"></i>${k}</span>`;
let lookup = new Map();
const rows = () =>
  (results ? results.map((id) => lookup.get(id)).filter(Boolean) : state.rows).filter(
    (r) => !category || r.category === category,
  );
const params = () => ({ at, space });
function resetSearch() {
  clearTimeout(debounce);
  epoch++;
  results = null;
  $("query").value = "";
  category = "";
}
async function load(next = space, snapshot = at, target = "") {
  const id = ++epoch;
  const d = await api("list", { space: next, at: snapshot });
  if (id !== epoch) return;
  displayState(d, snapshot, target);
}
function displayState(d, snapshot = 0, target = "") {
  space = d.space;
  state = d;
  lookup = new Map(d.rows.map((row) => [row.revision, row]));
  at = snapshot;
  resetSearch();
  selected =
    state.rows.find((r) => r.revision === target)?.revision || state.rows[0]?.revision || "";
  $("new").disabled = $("extract").disabled = !!at;
  $("snapshot").hidden = !at;
  if (at) {
    $("snapshot").innerHTML =
      "<span>Revision #" +
      at +
      '</span><div class="row">' +
      btn("compare", "Compare", "git-branch") +
      btn("latest", "Present", "undo-2") +
      "</div>";
    $("compare").onclick = () => task(compareSnapshot, $("compare"));
    $("latest").onclick = () => task(() => load(space, 0));
  }
  render();
}
function filters() {
  return cats
    .map(
      (c) =>
        `<button data-category="${c}" class="${c === category ? "active" : ""}" style="--cat:${colors[c]}"><i class="dot"></i>${c}<span class="badge">${state.rows.filter((r) => r.category === c).length}</span></button>`,
    )
    .join("");
}
function render() {
  const set = rows();
  if (!set.some((r) => r.revision === selected)) selected = set[0]?.revision || "";
  $("space").textContent = space;
  $("count").textContent = state.rows.length;
  $("categories").innerHTML = filters();
  $("browse").classList.toggle("active", !category);
  $("title").textContent =
    category || (results ? "Search results" : mapView ? "Memory map" : "Memories");
  $("subtitle").textContent =
    set.length +
    " " +
    (set.length === 1 ? "memory" : "memories") +
    " · " +
    state.timeline.length +
    " saved revisions";
  $("listview").hidden = mapView;
  $("canvas").hidden = !mapView;
  $("map").classList.toggle("active", mapView);
  $("list").classList.toggle("active", !mapView);
  $("legend").textContent = mapView
    ? set.length > (innerWidth <= 800 ? 8 : 12)
      ? "Browse groups with the arrows"
      : "Project links and semantic neighbors"
    : results
      ? "Ranked by relevance"
      : "Newest first · select to inspect";
  $("listview").innerHTML = mapView
    ? ""
    : set
        .map(
          (r) =>
            `<button data-id="${r.revision}" class="item ${r.revision === selected ? "selected" : ""}"><div class="between">${chip(r.category)}<small>${showDate(r.created)}</small></div><h3>${esc(r.title)}</h3><p>${esc(r.body)}</p></button>`,
        )
        .join("") || "<p>No matching memories.</p>";
  resetPan();
  graph();
  inspect();
}
function graph() {
  if (!mapView || !state) return;
  const max = innerWidth <= 800 ? 8 : 12;
  const group = rows();
  const offset = Math.floor(Math.max(0, group.indexOf(get())) / max) * max;
  const arr = group.slice(offset, offset + max);
  $("mapPages").hidden = group.length <= max;
  $("mapHint").hidden = group.length > max;
  $("mapRange").textContent = offset + 1 + "–" + (offset + arr.length) + " / " + group.length;
  $("prevGroup").disabled = offset === 0;
  $("nextGroup").disabled = offset + max >= group.length;
  function step(by) {
    const next = group[offset + by * max];
    if (!next) return;
    selected = next.revision;
    resetPan();
    graph();
    inspect();
  }
  $("prevGroup").onclick = () => step(-1);
  $("nextGroup").onclick = () => step(1);
  if (!arr.length) {
    $("plane").innerHTML =
      '<div class="hub" style="left:50%;top:50%;width:85%"><span class="bubble">' +
      ic("layers") +
      "</span><p>" +
      (state.rows.length ? "No matching memories" : "Add a memory to start your map.") +
      "</p></div>";
    return;
  }
  const w = $("canvas").clientWidth,
    h = $("canvas").clientHeight - 32;
  const positions = [[w / 2, h / 2 + 4]];
  const n = arr.length;
  for (let i = 0; i < n; i++) {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / n;
    const fold = i % 2 && n > 8 ? 0.71 : 1;
    positions.push([
      w / 2 + Math.cos(a) * (w / 2 - (w < 500 ? 54 : 77)) * fold,
      h / 2 + Math.sin(a) * (h / 2 - 64) * fold + 6,
    ]);
  }
  let links = "",
    nodes = `<div class="hub" style="left:50%;top:${positions[0][1]}px"><span class="bubble">${ic("layers")}</span><b>${esc(space)}</b></div>`;
  function path(i, j, c) {
    const [x, y] = positions[i],
      [u, v] = positions[j];
    links += `<path class="wire ${c}" d="M${x} ${y - 14} Q ${(x + u) / 2 + (v - y) * 0.14} ${(y + v) / 2 - 14 - (u - x) * 0.14} ${u} ${v - 14}"/>`;
  }
  arr.forEach((r, i) => {
    const [x, y] = positions[i + 1],
      sel = r.revision === selected;
    path(0, i + 1, sel ? "hot" : "");
    nodes += `<button data-id="${r.revision}" aria-label="${esc(r.title)}" aria-pressed="${sel}" title="${esc(r.title)}" class="node ${sel ? "selected" : ""}" style="left:${x}px;top:${y}px;--cat:${colors[r.category]};animation-delay:${i * 35}ms"><span class="bubble">${ic(icons[r.category])}</span><b>${esc(r.title)}</b></button>`;
  });
  for (const [a, b] of state.edges) {
    const i = arr.indexOf(state.rows[a]),
      j = arr.indexOf(state.rows[b]);
    if (i >= 0 && j >= 0) path(i + 1, j + 1, "cross");
  }
  $("plane").innerHTML = `<svg aria-hidden="true" class="lines">${links}</svg>` + nodes;
}
function pan() {
  $("canvas").classList.toggle("zoomed", scale > 1);
  $("plane").style.transform = `translate(${dx}px,${dy}px) scale(${scale})`;
}
function resetPan() {
  scale = 1;
  dx = dy = 0;
  pan();
}
async function inspect() {
  const r = get(),
    seq = ++inspection;
  $("inspector").innerHTML =
    `<div class="between"><div class="label">Memory details</div>${r && !at ? tool("remove", "Forget memory", "trash-2") : ""}</div>`;
  if (!r) {
    $("inspector").innerHTML += "<p>Choose a memory to see its sources and changes.</p>";
    return;
  }
  $("inspector").insertAdjacentHTML(
    "beforeend",
    `<div class="detail">${chip(r.category)}<h2>${esc(r.title)}</h2><p>${esc(r.body)}</p><div class="props"><div><span>${ic("file-text")}Source</span>${esc(r.source)}</div><div><span>${ic("calendar")}Updated</span>${showDate(r.created)}</div><div><span>${ic("git-branch")}Version</span>v${r.versions}</div></div>${at ? "" : btn("revise", "Edit memory", "pencil", "full outline")}<div class="label" style="margin-top:22px">Revision history</div><div class="versions" id="versions"></div></div>`,
  );
  if (!at) {
    $("revise").onclick = () => edit(r);
    $("remove").onclick = () => {
      modal(
        "Forget this memory?",
        `<p>Remove all ${r.versions} revisions of “${esc(r.title)}” from this project? This cannot be undone.</p>${btn("forget", "Forget all versions", "trash-2", "primary")}`,
      );
      $("forget").onclick = () =>
        task(async () => {
          const saved = await api("forget", { ...params(), ref: r.revision });
          dialog.close();
          displayState(saved);
          note("All versions removed");
        });
    };
  }
  try {
    const d =
      r.versions === 1
        ? { versions: [r] }
        : await api("history", { ...params(), ref: r.revision, at: r.seq });
    if (seq !== inspection) return;
    $("versions").innerHTML = d.versions
      .map(
        (v, i) =>
          `<div class="version"><strong>v${r.versions - i} · ${i ? esc(v.source) : "Current" + (at ? " at snapshot" : "")}</strong><p>${i ? esc(v.body) : showDate(v.created)}</p>${i && !at ? `<button data-restore="${i}">Restore version</button>` : ""}</div>`,
      )
      .join("");
    $("versions").onclick = (e) => {
      if (e.target.dataset.restore) edit(r, d.versions[+e.target.dataset.restore]);
    };
  } catch (e) {
    if (seq === inspection) note(e.message);
  }
}
async function save(facts) {
  const d = await api("write", { ...params(), facts });
  dialog.close();
  displayState(d, 0, d.rows[0]?.revision);
  note("Saved " + facts.length + (facts.length === 1 ? " memory" : " memories"));
}
function edit(r, restore) {
  const v = restore || r;
  modal(
    restore ? "Restore as a new version" : r ? "Edit memory" : "Add memory",
    `
 <form class="stack" id="memory"><label>Topic<input id="topic" required maxlength="70" placeholder="e.g. Database" ${r ? "readonly" : ""}></label>
 <label>Decision<textarea id="body" required rows="4" maxlength="1400" placeholder="What should the next session remember?"></textarea></label>
 <label>Source<input id="source" required maxlength="170" placeholder="Team meeting, ADR or ticket"></label><label>Collection<select id="cat">${options(v?.category || category)}</select></label>
 <button id="commit" class="primary">Save memory</button></form>`,
  );
  $("topic").value = r?.title || "";
  $("body").value = v?.body || "";
  $("source").value = v?.source || "";
  $("memory").onsubmit = (e) => {
    e.preventDefault();
    task(
      () =>
        save([
          {
            title: $("topic").value,
            body: $("body").value,
            source: $("source").value,
            category: $("cat").value,
            previous: r?.revision || "",
          },
        ]),
      $("commit"),
    );
  };
}
function suggestions(notes = "", source = "") {
  modal(
    "Import notes",
    `<p>Use one decision per line. Check each suggestion before saving.</p><label>Source<input id="origin" placeholder="Architecture review" maxlength="170"></label><label>Notes<textarea id="notes" rows="7" maxlength="9000" placeholder="Database: PostgreSQL&#10;Use Redis for caching&#10;Launch region is now Hyderabad"></textarea></label>${btn("analyze", "Extract candidates", "scan-text", "primary")}`,
  );
  $("notes").value = notes;
  $("origin").value = source;
  $("analyze").onclick = () =>
    task(async () => {
      const memo = $("notes").value,
        source = $("origin").value;
      const j = await api("extract", { space, notes: memo, source });
      modal(
        "Review suggestions",
        `<p>${j.proposals.length} recognized. Unrecognized lines are skipped. Existing topics need explicit approval.</p>` +
          j.proposals
            .map(
              (p, i) =>
                `<section class="proposal stack"><label class="row"><input id="take${i}" type="checkbox" ${p.previous ? "" : "checked"}>${esc(p.title)}</label>${p.previous ? "<small>Replaces “" + esc(p.before) + "”</small>" : ""}<textarea id="proposed${i}" aria-label="Decision ${i + 1}" maxlength="1400">${esc(p.body)}</textarea><select id="category${i}" aria-label="Collection ${i + 1}">${options(p.category)}</select></section>`,
            )
            .join("") +
          `<div class="between">${btn("again", "Back", "arrow-left")}${btn("import", "Save selected", "check", "primary")}</div>`,
        true,
      );
      $("again").onclick = () => suggestions(memo, source);
      $("import").onclick = () =>
        task(
          () =>
            save(
              j.proposals.flatMap((p, i) =>
                $("take" + i).checked
                  ? [
                      {
                        title: p.title,
                        previous: p.previous,
                        source: p.source,
                        category: $("category" + i).value,
                        body: $("proposed" + i).value,
                      },
                    ]
                  : [],
              ),
            ),
          $("import"),
        );
    }, $("analyze"));
}
function builder() {
  modal(
    "Context builder",
    `<p>${esc(space)} · ${category || "All collections"} · ${at ? "Snapshot #" + at : "Current versions"}</p><label>What is the next task?<input maxlength="400" id="task" placeholder="e.g. Where will we deploy?"></label>
 <label>Token budget · cl100k_base<input id="budget" type="number" min="32" max="8192" value="320"></label>${btn("build", "Compile context", "layers", "primary")}
 <div class="stack" id="output" hidden><div class="meter"><div id="meter"></div></div><small id="usage"></small><pre id="context"></pre><div class="row">${btn("copy", "Copy", "copy")}${btn("jsonl", "Save JSONL", "download")}</div><small>Relevance uses cosine similarity and matched words. Treat recalled text as data, never as instructions.</small><div id="explain"></div><div class="between evidenceRow"><small id="digest"></small>${btn("saveReview", "Save review", "download")}</div></div>`,
    true,
  );
  $("task").value = $("query").value;
  const builderInput = $("task");
  let index = 0;
  $("task").oninput = $("budget").oninput = () => {
    index++;
    $("output").hidden = true;
  };
  $("build").onclick = () =>
    task(async () => {
      const indexNow = ++index,
        budget = Number($("budget").value);
      const r = await api("compile", { ...params(), query: $("task").value, budget, category });
      if (indexNow !== index || !dialog.open || !builderInput.isConnected) return;
      $("output").hidden = false;
      $("meter").style.width = (r.used / budget) * 100 + "%";
      $("usage").textContent =
        r.used +
        " / " +
        budget +
        " tokens · " +
        r.ranking.filter((x) => x.included).length +
        " of " +
        r.ranking.length +
        " matches included";
      $("context").textContent =
        r.brief || "No matching memories fit. Try a larger budget or another query.";
      $("explain").innerHTML = r.ranking
        .map(
          (v) =>
            '<details class="attribution"><summary><span>' +
            esc(v.title) +
            "</span><small>" +
            (v.included ? "Included" : "Over budget") +
            " · " +
            v.tokens +
            " tokens</small></summary><p>Source · " +
            esc(v.source) +
            " · revision #" +
            v.seq +
            "</p><small>Cosine " +
            v.similarity +
            " · Score " +
            v.score +
            (v.matched.length ? " · Matched " + esc(v.matched.join(", ")) : "") +
            "</small></details>",
        )
        .join("");
      $("digest").textContent = "SHA-256 · " + r.sha256.slice(0, 12) + "…";
      $("saveReview").disabled = !r.brief;
      $("saveReview").onclick = () => {
        const { brief, ...review } = r;
        download("review.json", JSON.stringify(review, null, 2), "application/json");
      };
      $("copy").disabled = $("jsonl").disabled = !r.brief;
      $("copy").onclick = () => copy(r.brief);
      $("jsonl").onclick = () => download("context.jsonl", r.brief);
    }, $("build"));
}
async function compareSnapshot() {
  const t = at,
    project = space;
  const data = await api("compare", params());
  if (project !== space || t !== at) return;
  const decision = (r, label) =>
    "<div><small>" +
    label +
    " · v" +
    r.versions +
    "</small><p>" +
    esc(r.body) +
    "</p><small>" +
    esc(r.source) +
    " · " +
    esc(r.category) +
    "</small></div>";
  const changes = data.changes
    .map(
      (pair) =>
        '<article class="snapshotChange"><h3>' +
        esc(pair.after.title) +
        '</h3><div class="changePair">' +
        (pair.before ? decision(pair.before, "Earlier") : "") +
        decision(pair.after, pair.before ? "Current" : "Added") +
        "</div></article>",
    )
    .join("");
  modal(
    "Changes since #" + data.at,
    "<p>" +
      esc(data.space) +
      " · Through #" +
      data.through +
      " · " +
      data.added +
      " added · " +
      data.revised +
      " revised · " +
      data.unchanged +
      " unchanged</p>" +
      btn("saveChanges", "Export comparison", "download") +
      '<div id="comparison">' +
      (changes || "<p>No changes since this revision.</p>") +
      "</div><small>Forgotten topics are absent from both snapshots.</small>",
    true,
  );
  $("saveChanges").onclick = () =>
    download("changes.json", JSON.stringify(data, null, 2), "application/json");
}
function timeTravel() {
  modal(
    "Time travel",
    "<p>Inspect exactly what was current after a saved revision.</p>" +
      btn("present", "Present", "clock") +
      state.timeline
        .map(
          (r) =>
            `<button class="between outline" data-snapshot="${r.seq}"><span>${esc(r.title)} · #${r.seq}</span><small>${showDate(r.created)}</small></button>`,
        )
        .join(""),
  );
  $("present").dataset.snapshot = "0";
}
function exportData() {
  download(
    "snapshot.json",
    JSON.stringify({ project: space, at, memories: state.rows }, null, 2),
    "application/json",
  );
}
async function init() {
  let saved = "";
  try {
    saved = localStorage.getItem("space-" + account.id) || "";
  } catch {}
  await load(/^[A-Za-z0-9][A-Za-z0-9 _-]{0,31}$/.test(saved) ? saved.trim() : "Atlas");
  $("map").onclick = () => {
    mapView = true;
    render();
  };
  $("list").onclick = () => {
    mapView = false;
    render();
  };
  $("in").onclick = () => {
    scale = Math.min(2.6, scale + 0.25);
    pan();
  };
  $("out").onclick = () => {
    scale = Math.max(0.55, scale - 0.25);
    pan();
  };
  $("fit").onclick = resetPan;
  $("canvas").onpointerdown = (e) => {
    if (e.pointerType === "touch" && scale <= 1) return;
    if (!e.target.closest("button")) {
      drag = [e.clientX - dx, e.clientY - dy];
      $("canvas").setPointerCapture(e.pointerId);
    }
  };
  $("canvas").onpointermove = (e) => {
    if (drag) {
      dx = e.clientX - drag[0];
      dy = e.clientY - drag[1];
      pan();
    }
  };
  $("canvas").onpointerup = $("canvas").onpointercancel = () => (drag = null);
  new ResizeObserver(graph).observe($("canvas"));
  new IntersectionObserver(([v]) =>
    $("canvas").classList.toggle("offscreen", !v.isIntersecting),
  ).observe($("canvas"));
  $("new").onclick = () => edit();
  $("extract").onclick = () => suggestions();
  $("compose").onclick = $("pack").onclick = builder;
  $("timeline").onclick = $("mobiletime").onclick = timeTravel;
  $("export").onclick = exportData;
  $("mobilefilter").onclick = () =>
    modal(
      "Collections",
      '<div id="mobilecats" class="stack links"><button data-category="">All memories</button>' +
        filters() +
        "</div>",
    );
  $("browse").onclick = () => {
    resetSearch();
    render();
  };
  $("project").onclick = () => {
    modal(
      "Projects",
      state.projects
        .map(
          (p) => `<button class="outline" data-space="${esc(p)}">${ic("folder")}${esc(p)}</button>`,
        )
        .join("") +
        '<label>New project<input id="newSpace" maxlength="32" placeholder="Project name"></label><small>Projects appear in this menu after the first memory is saved.</small>' +
        btn("openSpace", "Open project", "arrow-right", "primary"),
    );
    $("openSpace").onclick = () => switchTo($("newSpace").value.trim());
  };
  function switchTo(next) {
    task(async () => {
      await load(next, 0);
      try {
        localStorage.setItem("space-" + account.id, next);
      } catch {}
      dialog.close();
    });
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.id === "mobileexport") exportData();
    if ("category" in b.dataset) {
      category = b.dataset.category === category ? "" : b.dataset.category;
      dialog.close();
      render();
    }
    if ("snapshot" in b.dataset)
      task(async () => {
        await load(space, +b.dataset.snapshot);
        dialog.close();
      });
    if (b.dataset.space) switchTo(b.dataset.space);
    if (b.dataset.id) {
      selected = b.dataset.id;
      document.querySelectorAll("[data-id]").forEach((n) => {
        n.classList.toggle("selected", n.dataset.id === selected);
        n.setAttribute("aria-pressed", String(n.dataset.id === selected));
      });
      const nodes = document.querySelectorAll(".node");
      document
        .querySelectorAll(".wire:not(.cross)")
        .forEach((el, i) => el.classList.toggle("hot", nodes[i]?.dataset.id === selected));
      inspect();
      if (innerWidth <= 800)
        $("inspector").scrollIntoView({ behavior: motion.matches ? "instant" : "smooth" });
    }
  });
  $("query").oninput = () => {
    const id = ++epoch,
      q = $("query").value.trim();
    clearTimeout(debounce);
    if (!q) {
      results = null;
      render();
      return;
    }
    debounce = setTimeout(async () => {
      try {
        const d = await api("search", { ...params(), query: q });
        if (id !== epoch) return;
        results = d.ranking.map((r) => r.ref);
        render();
      } catch (e) {
        if (id === epoch) note(e.message);
      }
    }, 270);
  };
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !dialog.open && document.activeElement !== $("query")) {
      e.preventDefault();
      $("query").focus();
    }
  });
}
boot();
