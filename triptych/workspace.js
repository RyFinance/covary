"use strict";
const $ = (id) => document.getElementById(id);
const esc = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const num = (x) => (x == null ? "—" : x.toLocaleString("en-US"));
const fmt = (x, d = 2) => (x == null ? "—" : x.toFixed(d));
const signed = (x) => (x == null ? "—" : (x > 0 ? "+" : "") + fmt(x));
const pct = (x) => (x == null ? "—" : fmt(x * 100, 1) + "%");
const odds = (counts) =>
  [0, 1].map((i) => {
    const total = counts[i] + counts[i + 2] + counts[i + 4] + counts[i + 6];
    return total ? (counts[i] + counts[i + 6]) / total : null;
  });
const statuses = {
  consistent: "Consistent",
  fragile: "Fragile",
  insufficient: "Insufficient",
  not_replicated: "Not replicated",
  unsupported: "Unsupported",
};
const badge = (status) =>
  '<span class="status ' + status + '">' + esc(statuses[status]) + "</span>";
const tag = (kind) =>
  '<span class="tag">' +
  (kind === "simulation" ? "SIMULATION" : "HISTORICAL REPLAY") +
  "</span>";
const colors = [
  "#efefef",
  "#929292",
  "#c6c6c6",
  "#a5a5a5",
  "#dadada",
  "#808080",
  "#f7f7f7",
  "#b4b4b4",
  "#999999",
  "#cecece",
  "#878787",
  "#bababa",
  "#e2e2e2",
  "#aaaaaa",
  "#cccccc",
];
const dl = (rows) =>
  "<dl>" +
  rows
    .map(([k, v]) => "<dt>" + esc(k) + "</dt><dd>" + esc(v) + "</dd>")
    .join("") +
  "</dl>";
const icon = (d) =>
  '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
const table = (headers, body) =>
  '<div class="table"><table><thead><tr>' +
  headers.map((h) => "<th>" + esc(h) + "</th>").join("") +
  "</tr></thead><tbody>" +
  body +
  "</tbody></table></div>";
const row = (items) =>
  "<tr>" + items.map((v) => "<td>" + esc(v) + "</td>").join("") + "</tr>";
const base = () => "/api/runs/" + record.key;
let record,
  index = 0,
  selected = [],
  period = "All",
  observer,
  currentKey,
  routeId = 0,
  timer;
const active = () => record.search.candidates[index];
const verdict = () =>
  record.evaluation.verdicts.find((v) => v.id === active()?.id);
const paragraphs = (lines) =>
  lines.map((s) => "<p>" + esc(s) + "</p>").join("");
function toast(text) {
  clearTimeout(timer);
  $("toast").textContent = text;
  $("toast").hidden = false;
  timer = setTimeout(() => ($("toast").hidden = true), 5000);
}
async function api(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Local request failed.");
  return data;
}
const post = (path, body, headers = {}) =>
  api(path, {
    method: "POST",
    body,
    headers: { "X-Triptych": "workspace", ...headers },
  });
function info(title, content) {
  $("infoTitle").textContent = title;
  $("infoText").innerHTML = content;
  $("info").showModal();
  $("info").scrollTop = 0;
}
let marketCatalog;
function setPreset() {
  const preset = marketCatalog.presets[$("universe").value];
  if (preset) {
    $("symbols").value = preset.symbols;
    $("asset").value = preset.asset;
  }
  intervalChanged();
}
function intervalChanged() {
  const minutes = parseInt($("interval").value),
    daily = $("interval").value === "1d";
  $("startRow").hidden = $("start").disabled = !daily;
  $("daysRow").hidden = $("days").disabled = daily;
  $("days").max = 30 * minutes;
  $("days").value = minutes * ($("asset").value === "stocks" ? 10 : 4);
  $("daily").checked = daily;
  marketHint();
}
$("interval").onchange = intervalChanged;
function marketHint() {
  if (!marketCatalog) return;
  const provider = marketCatalog.providers[$("provider").value];
  $("feedHint").textContent = !provider.configured
    ? "Key not configured. Set the provider key on the local server."
    : $("interval").value !== "1d"
      ? "Completed bars · UTC start. " +
        {
          stocks: "NYSE regular hours.",
          crypto: "24/7.",
          fx: "Sunday–Friday, 17:00 New York.",
        }[$("asset").value] +
        " At least 640 adjacent returns. Daily sync checks once per day."
      : $("provider").value === "lse"
        ? "Vault daily closes by UTC date. Stocks may include extended hours. The provider can limit history."
        : "Daily aggregates, adjusted=true. Plans with only two years of history may cover crypto but fall short of 641 equity prices.";
}
function providerChanged() {
  const massive = $("provider").value === "massive";
  const start = new Date();
  start.setUTCFullYear(start.getUTCFullYear() - (massive ? 2 : 10));
  $("start").value = start.toISOString().slice(0, 10);
  $("universe").value = massive ? "crypto" : "sectors";
  setPreset();
}
async function loadMarkets() {
  try {
    marketCatalog = await api("/api/markets");
    for (const [id, p] of Object.entries(marketCatalog.providers)) {
      $("provider").querySelector('[value="' + id + '"]').textContent =
        p.name + (p.configured ? " · key available" : " · no key");
    }
    $("universe").innerHTML =
      Object.entries(marketCatalog.presets)
        .map(
          ([id, entry]) =>
            '<option value="' + id + '">' + esc(entry.label) + "</option>",
        )
        .join("") + '<option value="custom">Custom symbols</option>';
    if (
      !marketCatalog.providers.lse.configured &&
      marketCatalog.providers.massive.configured
    )
      $("provider").value = "massive";
    providerChanged();
  } catch (e) {
    $("feedHint").textContent = e.message;
  }
}
$("provider").onchange = providerChanged;
$("universe").onchange = setPreset;
$("asset").onchange = () => {
  $("universe").value = "custom";
  intervalChanged();
};
$("symbols").oninput = () => {
  $("universe").value = "custom";

  marketHint();
};
loadMarkets();

function feedLine() {
  const { feed, manifest: m, key } = record;
  if (!m.source.market) return "";
  const latest = feed.key && feed.key !== key;
  return (
    '<div class="feedline row"><span class="caps">' +
    esc(m.source.market.interval || "1D") +
    " / " +
    esc(m.source.market.asset) +
    "</span><span>Data through " +
    esc(m.panel.end) +
    "</span><span>Fetched " +
    esc(m.source.retrieved.slice(0, 16).replace("T", " ")) +
    " UTC</span>" +
    (latest ? '<a href="#run/' + esc(feed.key) + '">Open latest ↗</a>' : "") +
    (feed.error ? '<span class="neg">' + esc(feed.error) + "</span>" : "") +
    '<button id="watch" class="push" title="' +
    (feed.daily ? "Pause daily updates" : "Enable daily updates") +
    '">Daily sync ' +
    (feed.daily ? "ON" : "OFF") +
    '</button><button id="refresh">↻ Refresh data</button></div>'
  );
}
function activateFeed() {
  if (!$("refresh")) return;
  const key = record.key;
  async function update(action) {
    const btn = $("refresh"),
      toggle = $("watch");
    const label = btn.textContent;
    btn.disabled = toggle.disabled = true;
    if (action === "refresh") btn.textContent = "Fetching bars…";
    try {
      const result = await post("/api/runs/" + key + "/" + action);
      if (record.key !== key || !btn.isConnected) return;
      if (action === "refresh") {
        if (result.key !== key) location.hash = "run/" + result.key;
        else await route();
        toast(
          result.unchanged
            ? "No change to the saved prices."
            : "New market snapshot saved.",
        );
      } else {
        record.feed = result;
        toggle.textContent = "Daily sync " + (result.daily ? "ON" : "OFF");
        toggle.title = result.daily
          ? "Pause daily updates"
          : "Enable daily updates";
        toast(
          result.daily
            ? "Daily refresh enabled for this panel."
            : "Daily refresh paused for this panel.",
        );
      }
    } catch (e) {
      toast(e.message);
    } finally {
      btn.disabled = toggle.disabled = false;
      btn.textContent = label;
    }
  }
  $("refresh").onclick = () => update("refresh");
  $("watch").onclick = () => update(record.feed.daily ? "pause" : "watch");
}
// A scheduled update never replaces an analysis under inspection.
setInterval(async () => {
  const line = document.querySelector(".feedline");
  if (!line || document.hidden || $("refresh").disabled) return;
  const before = record.feed;
  if (!before?.options) return;
  try {
    const feeds = await api("/api/feeds");
    const latest = feeds.find(
      (f) => JSON.stringify(f.options) === JSON.stringify(before.options),
    );
    if (
      !latest ||
      !line.isConnected ||
      $("refresh").disabled ||
      JSON.stringify(latest) === JSON.stringify(record.feed)
    )
      return;
    record.feed = latest;
    line.outerHTML = feedLine();
    activateFeed();
  } catch {
    /* Leave the last complete run visible during a server restart. */
  }
}, 60000);

function feedList(feeds) {
  if (!feeds.length) return "";
  return (
    '<section class="box feeds"><div class="row head"><h2>Market feeds</h2><span class="count">Daily while the local server runs</span></div>' +
    table(
      ["Source", "Symbols", "Data through", "Last check · UTC", "Sync", ""],
      feeds
        .map(
          (f) =>
            '<tr data-run="' +
            esc(f.key) +
            '"><td><button class="link">' +
            esc(
              f.options.provider === "lse"
                ? "London Strategic Edge"
                : "Massive",
            ) +
            " · " +
            esc(f.options.interval || "1D") +
            "</button></td><td>" +
            esc(f.options.symbols.join(" ")) +
            "</td><td>" +
            esc(f.end) +
            "</td><td>" +
            esc(f.checked.slice(0, 16).replace("T", " ")) +
            "</td><td>" +
            (f.error
              ? '<span class="neg">Failed</span>'
              : f.daily
                ? '<span class="pos">ON</span>'
                : "OFF") +
            "</td><td>Open →</td></tr>",
        )
        .join(""),
    ) +
    "</section>"
  );
}

function scenario() {
  const type = $("inputType").value;
  $("upload").hidden = type !== "upload";
  $("market").hidden = type !== "market";
  $("start").disabled = type !== "market" || $("interval").value !== "1d";
  $("days").disabled = type !== "market" || $("interval").value === "1d";
  $("submit").textContent = type === "market" ? "Fetch & run →" : "Start run →";
  $("scenario").textContent =
    {
      demo: "13 currencies in USD, 2000–2025. Federal Reserve noon buying rates. A public historical replay.",
      noise: "Five independent series. An empty selection is a valid result.",
      planted:
        "A, B and C have a planted sign interaction throughout 4,000 simulated periods.",
      reversal:
        "The planted sign interaction switches direction in the second half.",
    }[type] || "";
  $("error").textContent = "";
}
$("inputType").onchange = scenario;
$("new").onclick = () => {
  scenario();
  $("create").showModal();
};
document
  .querySelectorAll(".close")
  .forEach((b) => (b.onclick = () => b.closest("dialog").close()));
$("request").onsubmit = async (e) => {
  e.preventDefault();
  const type = $("inputType").value,
    file = $("file").files[0],
    btn = $("submit");
  $("error").textContent = "";
  btn.disabled = true;
  btn.textContent = "Running search + replay…";
  try {
    let result;
    if (type === "market") {
      btn.textContent = "Fetching market data…";
      result = await post(
        "/api/market",
        JSON.stringify({
          provider: $("provider").value,
          asset: $("asset").value,
          symbols: $("symbols").value,
          start: $("start").value,
          interval: $("interval").value,
          days: Number($("days").value),
          daily: $("daily").checked,
        }),
        { "Content-Type": "application/json" },
      );
    } else if (type === "upload") {
      if (!file || !file.size || file.size > 32 * 1024 ** 2)
        throw Error("Select a nonempty CSV up to 32 MiB.");
      result = await post("/api/upload", file, {
        "X-Options": encodeURIComponent(
          JSON.stringify({
            title: file.name,
            units: $("units").value,
            kind: $("kind").value,
            source: $("source").value,
          }),
        ),
      });
    } else
      result = await post(
        type === "demo" ? "/api/demo" : "/api/simulate/" + type,
      );
    $("create").close();
    $("request").reset();
    if (marketCatalog) providerChanged();
    $("main").innerHTML = '<div class="wait">Opening run…</div>';
    const next = "#run/" + result.key;
    if (location.hash === next) await route();
    else location.hash = next;
    if (result.unchanged)
      toast("Identical data. Opened the existing snapshot.");
  } catch (err) {
    $("error").textContent = err.message;
    if (!$("create").open) toast(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent =
      $("inputType").value === "market" ? "Fetch & run →" : "Start run →";
  }
};
function spark(j, color) {
  const x = record.points.slice(-90).map((r) => r[j]),
    valid = x.filter((v) => v != null);
  let lo = Math.min(...valid),
    hi = Math.max(...valid);
  let path = x
    .map((v, i) =>
      v == null
        ? ""
        : (i && x[i - 1] != null ? "L" : "M") +
          i +
          " " +
          (17 - (14 * (v - lo)) / (hi - lo || 1)).toFixed(1),
    )
    .join("");
  return (
    '<svg viewBox="0 0 90 20" preserveAspectRatio="none" aria-hidden="true"><path d="' +
    path +
    '" fill="none" stroke="' +
    color +
    '" stroke-width="1" vector-effect="non-scaling-stroke"/></svg>'
  );
}
function instruments() {
  const names = record.manifest.panel.series;
  const prices = record.manifest.units === "prices";
  $("list").innerHTML = names
    .map((name, j) => {
      const i = selected.indexOf(j),
        color = colors[i] || "#818181";
      const last = record.points.at(-1)[j];
      const value =
        last == null ? "—" : prices ? Number(last.toPrecision(5)) : pct(last);
      return (
        '<button class="series" aria-pressed="' +
        (i !== -1) +
        '" title="' +
        esc(name) +
        " · " +
        esc(last ?? "Missing") +
        '" data-col="' +
        j +
        '" style="--color:' +
        color +
        '"><span><i></i>' +
        esc(name) +
        "</span>" +
        spark(j, color) +
        "<span>" +
        value +
        "</span></button>"
      );
    })
    .join("");
  $("legend").innerHTML = selected
    .map(
      (j, i) =>
        '<span class="key" style="--color:' +
        colors[i] +
        '"><i></i>' +
        esc(names[j]) +
        "</span>",
    )
    .join("");
  draw();
}
function draw() {
  const canvas = $("chart");
  if (!canvas) return;
  const prices = record.manifest.units === "prices",
    dates = record.dates;
  const w = canvas.clientWidth,
    h = canvas.clientHeight,
    dpr = window.devicePixelRatio || 1;
  if (w < 100 || h < 100) return;
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.scale(dpr, dpr);
  const split = record.manifest.panel.split,
    start =
      period === "Replay"
        ? split
        : period === "Latest"
          ? Math.max(0, dates.length - 120)
          : 0,
    end = period === "Search" ? split : dates.length;
  const l = 44,
    r = w - 18,
    t = 27,
    b = h - 29,
    step = (r - l) / (end - start - 1);
  const x = (i) => l + (i - start) * step;
  const points = record.points.slice(start, end);
  let lo = Infinity,
    hi = -Infinity;
  const lines = selected.map((j) => {
    const base = prices ? points.find((row) => row[j] != null)?.[j] : 1;
    return points.map((row) => {
      let v = row[j] == null ? null : (row[j] / base) * 100;
      if (!Number.isFinite(v)) return null;
      lo = Math.min(lo, v);
      hi = Math.max(hi, v);
      return v;
    });
  });
  if (!Number.isFinite(lo)) {
    lo = 0;
    hi = 1;
  }
  if (hi === lo) {
    lo--;
    hi++;
  }
  const rough = (hi - lo) / 4,
    scale = 10 ** Math.floor(Math.log10(rough));
  const unit =
    [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]
      .map((v) => v * scale)
      .find((v) => v >= rough) || rough;
  lo = Math.floor(lo / unit) * unit;
  hi = Math.ceil(hi / unit) * unit;
  const y = (v) => b - ((b - t) * (v - lo)) / (hi - lo);
  const text = (s, x, y, align = "left", color = "#959595") => {
    ctx.fillStyle = color;
    ctx.textAlign = align;
    ctx.font = "10.5px Menlo,Consolas,monospace";
    ctx.fillText(s, x, y);
  };
  const rule = (x1, y1, x2, y2, color, dash = []) => {
    ctx.setLineDash(dash);
    ctx.strokeStyle = color;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
    ctx.setLineDash([]);
  };
  const xb = x(split);
  if (period === "All") {
    ctx.fillStyle = "#d6d6d606";
    ctx.fillRect(xb, t, r - xb, b - t);
    rule(xb, t - 8, xb, b, "#747474", [4, 4]);
    text("SEARCH", xb - 9, 15, "right");
    text("REPLAY", xb + 9, 15, "left", "#bbbbbb");
  } else text(period.toUpperCase(), l, 15);
  for (let i = 0; i <= Math.round((hi - lo) / unit); i++) {
    const val = lo + i * unit,
      yy = y(val);
    rule(l, yy, r, yy, "#323232", [3, 3]);
    text(Number(val.toFixed(4)) + (prices ? "" : "%"), l - 7, yy + 3, "right");
  }
  const ticks = w < 450 ? 4 : 6,
    short = dates[start].slice(0, 4) === dates[end - 1].slice(0, 4);
  for (let i = 0; i <= ticks; i++) {
    const n = Math.round(start + ((end - start - 1) * i) / ticks);
    text(
      dates[n].endsWith("Z")
        ? dates[start].slice(0, 10) === dates[end - 1].slice(0, 10)
          ? dates[n].slice(11, 16)
          : dates[n].slice(5, 10)
        : short
          ? dates[n].slice(5)
          : dates[n].slice(0, 4),
      x(n),
      b + 20,
      i === 0 ? "left" : i === ticks ? "right" : "center",
    );
  }
  const interval = record.manifest.source.market?.interval;
  const breaks = interval
    ? dates
        .slice(start, end)
        .map(
          (d, n) =>
            n > 0 &&
            Date.parse(d) - Date.parse(dates[start + n - 1]) !==
              parseInt(interval) * 60000,
        )
    : [];
  lines.forEach((line, i) => {
    ctx.beginPath();
    ctx.lineWidth = 1.25;
    ctx.strokeStyle = colors[i];
    ctx.setLineDash([[], [7, 3], [2, 3], [8, 3, 2, 3]][i % 4]);
    ctx.lineJoin = "round";
    // Keep each bucket's extrema and every missing-data break at display resolution.
    const stride = Math.max(1, Math.floor(line.length / (r - l)));
    let pen = false;
    for (let k = 0; k < line.length; k += stride) {
      let min = k,
        max = k,
        gap = false;
      const stop = Math.min(k + stride, line.length);
      for (let n = k; n < stop; n++) {
        if (line[n] == null || breaks[n]) gap = true;
        if (line[n] < line[min]) min = n;
        if (line[n] > line[max]) max = n;
      }
      const emit = (n) => {
        if (line[n] == null) {
          pen = false;
          return;
        }
        if (breaks[n]) pen = false;
        ctx[pen ? "lineTo" : "moveTo"](x(start + n), y(line[n]));
        pen = true;
      };
      if (gap || stride <= 3) {
        for (let n = k; n < stop; n++) emit(n);
      } else {
        emit(k);
        emit(Math.min(min, max));
        emit(Math.max(min, max));
        emit(stop - 1);
      }
    }
    ctx.stroke();
    ctx.setLineDash([]);
    if (line.at(-1) != null) {
      ctx.fillStyle = colors[i];
      ctx.beginPath();
      ctx.arc(r, y(line.at(-1)), 2.6, 0, Math.PI * 2);
      ctx.fill();
    }
  });
  const img = ctx.getImageData(0, 0, canvas.width, canvas.height),
    tip = $("tooltip");
  tip.hidden = true;
  let at = end - 1;
  function inspect(i) {
    at = Math.max(start, Math.min(end - 1, i));
    ctx.putImageData(img, 0, 0);
    const px = x(at);
    rule(px, t, px, b, "#afafaf", [3, 3]);
    tip.innerHTML =
      dates[at] +
      lines
        .map((line, j) => {
          const v = line[at - start];
          if (v != null) {
            ctx.fillStyle = colors[j];
            ctx.beginPath();
            ctx.arc(px, y(v), 3, 0, Math.PI * 2);
            ctx.fill();
          }
          return (
            '<div style="color:' +
            colors[j] +
            '">' +
            esc(record.manifest.panel.series[selected[j]]) +
            " <b>" +
            fmt(v) +
            (v != null && !prices ? "%" : "") +
            "</b></div>"
          );
        })
        .join("");
    tip.hidden = false;
    tip.style.left =
      Math.max(
        0,
        px + tip.offsetWidth + 12 > w ? px - tip.offsetWidth - 12 : px + 12,
      ) + "px";
  }
  canvas.onpointermove = (e) =>
    inspect(start + Math.round((e.offsetX - l) / step));
  canvas.onpointerleave = canvas.onblur = () => {
    tip.hidden = true;
    ctx.putImageData(img, 0, 0);
  };
  canvas.onkeydown = (e) => {
    if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
      e.preventDefault();
      inspect(at + (e.key === "ArrowLeft" ? -1 : 1));
    }
  };
}
function eventText(e) {
  return (
    (e.transform === "absolute"
      ? "|" + e.series + "| > " + fmt(e.threshold * 100, 4) + "%"
      : e.series + " > 0") + (e.lag ? " · prior row" : "")
  );
}
const eventName = (e) =>
  e.transform === "absolute" ? "|" + e.series + "|" : e.series;
const pair = (c) => c.spec.events.slice(0, 2).map(eventName).join(" × ");
function assessment() {
  const c = active(),
    v = verdict();
  if (!c)
    return '<div class="head row"><h2>Replay evidence</h2></div><div class="empty"><h2>No candidates</h2><p>The search submitted an empty family. No later test was run.</p><button data-detail="search">Inspect screening</button></div>';
  if (v.status === "unsupported")
    return (
      '<div class="empty">' +
      badge(v.status) +
      paragraphs([v.reason]) +
      "</div>"
    );
  const [a, b, d] = c.spec.events;
  let lead = esc(c.description);
  if (a.transform === "return" && b.transform === "return") {
    const [low, high] = odds(v.counts);
    if (low != null && high != null)
      lead =
        "Signs agreed on <strong>" +
        pct(high) +
        "</strong> of later rows when " +
        esc(eventText(d)) +
        ", versus <strong>" +
        pct(low) +
        "</strong> otherwise.";
  }
  const values = v.groups.map((g) => g.effect);
  const matches = values.filter((x) => x != null && x * c.effect > 0).length;
  const min = Math.min(0, ...values),
    max = Math.max(0, ...values),
    span = max - min || 1,
    axis = (-100 * min) / span;
  const bars = values
    .map((x, i) => {
      const g = v.groups[i],
        color = x * c.effect > 0 ? "#dedede" : "#858585";
      return (
        '<button aria-label="' +
        esc([g.start, g.end, signed(x)].join(" / ")) +
        '" data-bar="' +
        i +
        '"><b style="--color:' +
        color +
        ";--y:" +
        (axis + (100 * Math.min(0, x)) / span) +
        "%;--h:" +
        (Math.abs(x) * 100) / span +
        '%"></b></button>'
      );
    })
    .join("");
  return (
    '<div class="row head"><h2>Replay evidence</h2><span class="push">' +
    badge(v.status) +
    '</span></div><div class="verdict"><h2>' +
    esc(pair(c)) +
    "</h2><p>" +
    lead +
    "</p>" +
    '<div class="metrics">' +
    [
      ["Mean effect", signed(v.effect)],
      ["Adj. p", v.p_adjusted == null ? "—" : v.p_adjusted.toPrecision(2)],
      ["95% CI", v.interval ? v.interval.map((x) => fmt(x)).join("–") : "—"],
    ]
      .map(
        ([k, x]) =>
          '<div class="metric"><small>' +
          k +
          "</small><strong>" +
          x +
          "</strong></div>",
      )
      .join("") +
    "</div>" +
    '<div class="row caps">Log interaction <span class="push">' +
    matches +
    '/8 aligned</span></div><div class="bars" style="--axis:' +
    axis +
    '%">' +
    bars +
    '</div><div id="barNote">' +
    v.groups[0].start +
    " → " +
    v.groups.at(-1).end +
    '</div><button class="quiet inspect" data-detail="evidence">Inspect counts &amp; groups ↗</button></div>'
  );
}
function resultTable() {
  const s = record.search;
  const body = s.candidates
    .map((c, i) => {
      const v = record.evaluation.verdicts.find((v) => v.id === c.id);
      return (
        '<tr data-index="' +
        i +
        '" class="' +
        (i === index ? "selected" : "") +
        '"><td><button class="link" data-select="' +
        i +
        '">' +
        esc(pair(c)) +
        '</button></td><td class="left">' +
        esc(eventText(c.spec.events[2])) +
        "</td><td>" +
        fmt(c.score) +
        "</td><td>" +
        signed(c.effect) +
        "</td><td>" +
        signed(v.effect) +
        "</td><td>" +
        num(v.n_complete) +
        "</td><td>" +
        badge(v.status) +
        '</td><td><button class="quiet" data-detail="evidence">Details ↗</button></td></tr>'
      );
    })
    .join("");
  const v = verdict();
  let note = v ? esc(v.reason) + " Shared market factors remain possible." : "";
  if (record.study) {
    const basket = record.study.post_hoc.basket;
    note =
      "Changing the quote from USD to a currency basket reduced the pooled interaction from " +
      fmt(basket.same_rows.effect) +
      " to " +
      fmt(basket.basket_numeraire.effect) +
      ". Common dollar exposure could explain this pattern.";
  }
  return (
    '<div class="row head"><h2>Candidates</h2><span class="count">' +
    s.candidates.length +
    '</span><div class="row push summary"><span><strong>' +
    num(s.attempted) +
    "</strong> attempted</span>→<span><strong>" +
    num(s.binary_pass) +
    "</strong> binary passes</span>→<span><strong>" +
    num(s.qualifying) +
    '</strong> qualified</span></div><button class="' +
    (innerWidth <= 980 ? "push" : "") +
    '" data-detail="search">Search details ↗</button></div>' +
    (body
      ? table(
          [
            "Pair",
            "Condition",
            "Gain (bits)",
            "Search effect",
            "Replay mean",
            "Complete rows",
            "Replay status",
            "",
          ],
          body,
        ) +
        '<div class="note"><b>' +
        (record.study ? "Quote sensitivity" : "Interpretation") +
        "</b><span>" +
        note +
        " " +
        v.flags.map(esc).join(" ") +
        "</span></div>"
      : '<div class="empty"><h2>No candidates advanced</h2><p>' +
        (s.eligible
          ? "No specification met all search criteria."
          : "No specification had enough observations in every block.") +
        "</p>" +
        s.near_misses
          .map(
            (m) =>
              "Failed selection · " +
              esc(m.title) +
              " — " +
              esc(m.reason) +
              ". Never replayed.",
          )
          .join("") +
        "</div>")
  );
}
function choose(i) {
  index = i;
  const names = record.manifest.panel.series;
  selected = active()
    ? [...new Set(active().spec.events.map((e) => names.indexOf(e.series)))]
    : [0, 1, 2];
  $("assessment").innerHTML = assessment();
  $("results").innerHTML = resultTable();
  instruments();
  document.querySelectorAll("[data-bar]").forEach((btn) => {
    btn.onpointerenter =
      btn.onfocus =
      btn.onclick =
        () => {
          const g = verdict().groups[btn.dataset.bar];
          $("barNote").textContent =
            g.start + " → " + g.end + "   " + signed(g.effect);
        };
  });
}
function details(type) {
  const { evaluation: ev, manifest: m, search: s } = record,
    p = m.panel;
  if (type === "search")
    return info(
      "Search details",
      dl([
        ["Attempted", num(s.attempted)],
        ["Eligible", num(s.eligible)],
        ["Stable", num(s.stable)],
        ["Binary passes", num(s.binary_pass)],
        ["Four-state fit failures", num(s.fit_failures)],
        ["Passed both", num(s.qualifying)],
        ["Frozen after filtering", s.candidates.length],
      ]) +
        "<p>Rank by the weaker gain after the binary search penalty. Remove repeated sets and pairs and keep at most five. Scores in bits are ranking statistics.</p><h3>Chronology</h3>" +
        dl([
          ["Search", p.start + " → " + p.search_end],
          ["Later input", p.replay_start + " → " + p.end],
          ["Skipped boundary rows", ev.embargo],
          ["Multiplicity", ev.n_submitted + " submitted"],
        ]) +
        paragraphs(ev.limitations),
    );
  if (type === "run")
    return info(
      "Run record",
      dl([
        ["Run ID", record.key],
        ["Created", m.created],
        ["Source", m.source.source],
        ...(m.source.market
          ? [
              [
                "Requested dates",
                (m.source.market.start || m.source.requested_start) +
                  " → " +
                  m.source.requested_end,
              ],
              ["Fetched UTC", m.source.retrieved],
              ["Calendar", m.source.calendar],
              ["Last sync attempt", record.feed.checked || "Manual fetch"],
              ...Object.entries(m.source.coverage).map(([symbol, c]) => [
                symbol,
                c.first + " → " + c.last + " · " + num(c.bars) + " bars",
              ]),
            ]
          : []),
        ["Values", m.units],
        ["Observations", num(p.rows)],
        [
          "Software",
          "Covary " +
            m.software.version +
            " / Python " +
            m.software.python +
            " / NumPy " +
            m.software.numpy,
        ],
        ["Input SHA-256", m.sha256["input.csv"]],
        ["Plan ID", ev.plan_id],
      ]) +
        "<h3>Missing returns by series</h3>" +
        dl(p.series.map((n, j) => [n, num(p.missing[j])])) +
        paragraphs(ev.limitations),
    );
  const c = active(),
    v = verdict();
  let extra = "";
  if (record.study) {
    const post = record.study.post_hoc,
      g = post.gaussian_prefix;
    extra =
      "<h3>Post-hoc challenge · H.10</h3><p>Quoting the three series against the other ten currencies reduced the pooled interaction from " +
      fmt(v.pooled_effect) +
      " to " +
      fmt(post.basket.basket_numeraire.effect) +
      ". In " +
      num(g.draws) +
      " Gaussian simulations fitted to the earlier returns, the middle 95% of estimates ranged from " +
      fmt(g.quantiles_025_50_975[0]) +
      " to " +
      fmt(g.quantiles_025_50_975[2]) +
      ". This comparison is exploratory.</p>";
  }
  info(
    "Candidate evidence",
    badge(v.status) +
      paragraphs([v.reason, ...v.flags]) +
      dl(c.spec.events.map((e, i) => ["ABC"[i], eventText(e)])) +
      "<h3>Estimates</h3>" +
      dl([
        ["Search gain", fmt(c.score) + " bits"],
        ["Four-state gain", fmt(c.refined_gain) + " bits"],
        ["Pooled log interaction", signed(v.pooled_effect)],
        ["Mean of group estimates", signed(v.effect)],
        [
          "95% simultaneous interval",
          v.interval?.map((n) => fmt(n, 4)).join(" to ") || "—",
        ],
        ["Adjusted p", v.p_adjusted?.toPrecision(5) ?? "—"],
        ["Complete rows", num(v.n_complete)],
      ]) +
      extra +
      "<h3>Observed binary counts</h3>" +
      table(
        ["ABC", "Search", "Replay"],
        c.counts
          .map((n, i) => row([i.toString(2).padStart(3, "0"), n, v.counts[i]]))
          .join(""),
      ) +
      "<h3>Replay groups</h3>" +
      table(
        ["Start", "End", "Rows", "Effect"],
        v.groups
          .map((g) =>
            row([
              g.start,
              g.end,
              g.counts.reduce((a, b) => a + b, 0),
              signed(g.effect),
            ]),
          )
          .join(""),
      ) +
      "<h3>Market proxy strata</h3>" +
      dl(
        Object.entries(v.proxy_strata).map(([k, g]) => [
          k.replace("_", " "),
          signed(g.effect),
        ]),
      ) +
      paragraphs(ev.limitations),
  );
}
function workspace() {
  period = "All";
  const { manifest: m } = record,
    p = m.panel,
    prices = m.units === "prices";
  $("main").innerHTML =
    '<div class="row title"><div><div class="row small"><h1>' +
    esc(
      m.source.series
        ? m.source.title.replace(" · 13 currencies", "")
        : m.source.title,
    ) +
    "</h1>" +
    tag(m.kind) +
    "</div>" +
    '<div class="meta"><span>' +
    p.start +
    " — " +
    p.end +
    "</span><span>" +
    p.series.length +
    " series</span><span>" +
    num(p.rows) +
    " observations</span><span>" +
    esc(m.units) +
    "</span></div></div>" +
    '<div class="row toolbar push"><button data-detail="run">Run record</button><button id="replay">' +
    icon("M4 11a8 8 0 1 1 2 6M4 4v7h7") +
    'Reproduce</button><div class="menu"><button id="export" aria-expanded="false">' +
    icon("M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5") +
    'Export ▾</button><section hidden id="downloads">' +
    [
      ["report", "Offline report · HTML"],
      ["evidence", "Evidence · JSON"],
      ["bundle", "Full run with input · ZIP"],
    ]
      .map(
        ([k, label]) =>
          '<a download href="' + base() + "/" + k + '">' + label + "</a>",
      )
      .join("") +
    "</section></div></div></div>" +
    feedLine() +
    '<div class="grid"><section class="box instruments"><div class="head row"><h2>Series</h2><span class="count">' +
    p.series.length +
    '</span><button class="push" id="reset">Reset</button></div><div class="row seriesLabel caps">Symbol<span class="push">Last</span></div><div id="list" class="list"></div></section>' +
    '<section class="box chart"><div class="row head"><h2>' +
    (prices ? "Indexed prices" : "Period returns") +
    '</h2><div class="row push tabs">' +
    ["All", "Search", "Replay", "Latest"]
      .map(
        (x) =>
          '<button data-period="' +
          x +
          '" class="' +
          (x === "All" ? "on" : "") +
          '">' +
          x +
          "</button>",
      )
      .join("") +
    '</div></div><div id="legend" class="row legend"></div><div class="plot"><canvas tabindex="0" id="chart" aria-label="Series chart. Arrow keys inspect observations."></canvas><div id="tooltip" class="tooltip" hidden></div></div><div class="chartfoot">' +
    (prices ? "First observed price in view = 100" : "Simple returns · %") +
    " · " +
    (prices && m.source.series ? "USD per currency unit" : "No gap filling") +
    "</div></section>" +
    '<section id="assessment" class="box"></section></div><section class="box" id="results"></section><footer><span>Diagnostic only · Historical consistency does not establish a cause or forecast.</span><span>PLAN ' +
    esc(record.evaluation.plan_id.slice(0, 12)) +
    "</span></footer>";
  choose(0);
  activateFeed();
  observer = new ResizeObserver(draw);
  observer.observe($("chart"));
  $("reset").onclick = () => choose(index);
  $("replay").onclick = async (e) => {
    const b = e.currentTarget,
      original = b.innerHTML;
    b.disabled = true;
    b.textContent = "Recomputing…";
    try {
      const result = await post(base() + "/replay");
      toast(
        result.legacy
          ? "Science records match · previous daily build ID restored."
          : "Exact match · Search, plan and evaluation reproduced.",
      );
    } catch (err) {
      toast(err.message);
    } finally {
      b.disabled = false;
      b.innerHTML = original;
    }
  };
}
function runs(list, feeds) {
  return (
    '<div class="row title"><h1>Run log</h1><span class="count">' +
    list.length +
    " saved locally</span></div>" +
    feedList(feeds) +
    '<section class="box">' +
    (list.length
      ? table(
          [
            "Dataset",
            "Type",
            "Series",
            "Rows",
            "Created · local",
            "Run ID",
            "",
          ],
          list
            .map(
              (r) =>
                '<tr data-run="' +
                esc(r.key) +
                '"><td><button class="link">' +
                esc(r.title) +
                "</button></td><td>" +
                tag(r.kind) +
                "</td><td>" +
                r.series +
                "</td><td>" +
                num(r.rows) +
                "</td><td>" +
                new Date(r.created).toLocaleString() +
                "</td><td>" +
                esc(r.key) +
                "</td><td>Open →</td></tr>",
            )
            .join(""),
        )
      : '<div class="empty">No saved runs yet.</div>') +
    "</section>"
  );
}
function studies(data) {
  const labels = {
    iid: "Independent noise",
    persistent: "Persistent noise",
    pair: "Correlated pair",
    latent: "Hidden state",
    availability: "Selective missingness",
    weak: "Weak parity",
    strong: "Strong parity",
    lagged: "Lagged sign / size",
    disappears: "Signal disappears",
    reverses: "Signal reverses",
    gaussian: "Common Gaussian factor",
  };
  const bar = (n, color) =>
    '<span class="studyBar"><b style="background:' +
    color +
    ";width:" +
    n +
    '%"></b></span>' +
    n;
  return (
    '<div class="narrow"><div class="row title"><h1>Benchmarks</h1><span class="tag">Recorded experiments</span></div><section class="box"><div class="info"><h2>Controlled trials · 1,100 simulated panels</h2><p>Each row covers 100 trials with five series. The last two columns count panels with at least one consistent replay. The simple scan always submits the highest standardized contrast. The engine can abstain or submit up to five.</p></div>' +
    table(
      [
        "Simulation",
        "Engine submitted",
        "Engine consistent",
        "Simple consistent",
      ],
      Object.entries(data.simulation)
        .map(
          ([k, v]) =>
            "<tr><td>" +
            labels[k] +
            "</td><td>" +
            v.submitted +
            "</td><td>" +
            bar(v.engine, colors[0]) +
            "</td><td>" +
            bar(v.simple, colors[1]) +
            "</td></tr>",
        )
        .join(""),
    ) +
    '<div class="note"><b>Failure mode</b>Shared drivers and observation bias can produce persistent associations. The simpler method recovered more weak signals.</div></section>' +
    '<section class="box"><div class="info"><h2>US industry portfolios · Historical replay</h2><p>Five candidates from 1960–2019 were checked on 1,676 later observations through October 2026. None cleared the checks.</p></div>' +
    table(
      ["Frozen specification", "Result"],
      data.industry
        .map(
          (v) =>
            "<tr><td>" +
            esc(v.title) +
            "</td><td>" +
            badge(v.status) +
            "</td></tr>",
        )
        .join(""),
    ) +
    "</section>" +
    '<section class="box"><div class="info"><h2>Verifier stress test</h2><p>Five fixed tests per simulation, 500 panels per row. A long-lived regime can mimic a stable effect even when the long-run interaction is zero.</p></div>' +
    table(
      ["Simulation", "Any rejection", "Consistent", "Any insufficient"],
      Object.entries(data.calibration)
        .map(([k, v]) =>
          row([labels[k] || "Slow regime switching", ...v.counts]),
        )
        .join(""),
    ) +
    "</section></div>"
  );
}
function method() {
  return (
    '<div class="narrow"><div class="row title"><h1>Method</h1></div><section class="box pad">' +
    [
      [
        "01 / Search",
        "The first half of returns goes to discovery. It tests whether the association of two binary events changes with a third event, either simultaneous or one observation earlier. Events are positive returns or absolute returns above the median fitted on the first quarter of the search period. Zero counts as nonpositive.",
      ],
      [
        "02 / Rank and freeze",
        "Four ordered blocks, minimum support, a search penalty and two pairwise comparisons filter candidates. Gain is measured in bits. It ranks candidates and does not establish significance. A separate implementation reconstructs counts and thresholds, checks the input fingerprint and freezes the complete submitted family.",
      ],
      [
        "03 / Replay",
        "The verifier skips the square root of the later sample size, rounded down, then applies the frozen events in eight chronological groups. Lags restart in each group. Missing data receive no vote. The effect is the difference in log odds ratios when the third event is true versus false, with 0.5 added per cell.",
      ],
      [
        "04 / Assess",
        "The mean of eight estimates has a two-sided t interval with seven degrees of freedom. Bonferroni correction covers all submitted candidates. Each group needs at least five observations per cell. Consistency requires the original direction in the interval, pooled result, both halves and peer strata.",
      ],
      [
        "05 / Interpret",
        "Fragile means the signed test passed but sensitivity checks failed or were unavailable. Insufficient means limited support or no measurable variance. Unsupported means the original specification failed audit. Not replicated means the later interval did not establish the original direction.",
      ],
      [
        "06 / Limits",
        "This workspace runs repeatable diagnostics only. It cannot establish prospective confirmation, novelty, profitability or causation. Shared market factors, selection and slow regime changes can invalidate broad interpretations. The separate prospective registry requires independent custody.",
      ],
      [
        "07 / Reproduce",
        "Reproduce checks the saved files and recomputes the three scientific records byte for byte. Export the ZIP to retain the input, manifest, frozen plan, results and report. The report and JSON exports omit the original CSV.",
      ],
    ]
      .map(([t, p]) => "<h3>" + t + "</h3><p>" + p + "</p>")
      .join("") +
    "</section></div>"
  );
}
document.addEventListener("click", (e) => {
  const target = e.target.closest("button,[data-run],[data-index]");
  if ($("downloads")) {
    $("downloads").hidden =
      target?.id === "export" ? !$("downloads").hidden : true;
    $("export").setAttribute("aria-expanded", !$("downloads").hidden);
  }
  if (!target) return;
  const { col, period: range, run, detail } = target.dataset;
  if (run) {
    location.hash = "run/" + run;
    return;
  }
  if (col !== undefined) {
    const j = Number(col);
    if (selected.includes(j) && selected.length === 1) {
      toast("Keep one series visible.");
      return;
    }
    selected = selected.includes(j)
      ? selected.filter((n) => n !== j)
      : [...selected, j];
    instruments();
    document
      .querySelector('[data-col="' + j + '"]')
      .focus({ preventScroll: true });
    return;
  }
  if (range) {
    period = range;
    document
      .querySelectorAll("[data-period]")
      .forEach((b) => b.classList.toggle("on", b === target));
    draw();
    return;
  }
  const tr = target.closest("[data-index]");
  if (tr) choose(Number(tr.dataset.index));
  if (detail) details(detail);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("downloads")) {
    $("downloads").hidden = true;
    $("export").setAttribute("aria-expanded", "false");
  }
});
async function route() {
  const id = ++routeId,
    page = location.hash.slice(1) || "workspace";
  observer?.disconnect();
  document
    .querySelectorAll("nav a")
    .forEach((a) =>
      a.classList.toggle(
        "active",
        a.hash === "#" + (page.startsWith("run/") ? "workspace" : page),
      ),
    );
  $("main").innerHTML = '<div class="wait">Loading local records…</div>';
  window.scrollTo(0, 0);
  try {
    let html;
    if (page === "method") html = method();
    else if (page === "runs")
      html = runs(await api("/api/runs"), await api("/api/feeds"));
    else if (page === "benchmarks") html = studies(await api("/api/studies"));
    else {
      let key = page.startsWith("run/") ? page.slice(4) : currentKey;
      if (!key) {
        const history = await api("/api/runs");
        if (id !== routeId) return;
        key = history[0]?.key;
        if (!key) {
          $("main").innerHTML =
            '<div class="wait">Running the Federal Reserve example on this computer…</div>';
          key = (await post("/api/demo")).key;
        }
      }
      if (!/^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/.test(key))
        throw Error("Invalid run ID.");
      const result = await api("/api/runs/" + key);
      if (id !== routeId) return;
      currentKey = key;
      record = result;
      workspace();
      return;
    }
    if (id === routeId) $("main").innerHTML = html;
  } catch (err) {
    if (id === routeId)
      $("main").innerHTML =
        '<div class="wait">' +
        esc(err.message) +
        ' <a href="#runs">Open run log</a></div>';
  }
}
window.addEventListener("hashchange", route);
route();
