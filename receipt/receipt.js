(() => {
  "use strict";
  const get = id => document.getElementById(id);
  const period = get("window"), input = get("input"), ticket = get("ticket");
  const ctx = ticket.getContext("2d");
  const year = new Date().getFullYear();
  const windows = {
    year: [year + "-01-01", year + " SO FAR", "Your year in"],
    month: ["30d", "LAST 30 DAYS", "Your month in"],
    week: ["7d", "LAST 7 DAYS", "Your week in"]
  };
  const causes = [
    ["idle gap longer than the cache TTL", "Long pause", "#105744"],
    ["conversation compacted", "Compaction", "#ba401e"],
    ["model switch", "Model switch", "#b28130"],
    ["prefix changed", "Prefix changed", "#516880"]
  ];
  const sample = {calls: 4812, sessions: 164, counts: [37, 16, 9, 6]};
  const ink = "#1b2822", green = "#105744", rust = "#b43717";
  const mono = 'Consolas, "Courier New", monospace';
  const fmt = n => n.toLocaleString("en-US");
  const total = numbers => numbers.reduce((sum, n) => sum + n, 0);
  const count = n => Number.isSafeInteger(n) && n >= 0 && n <= 1e9;
  const url = document.querySelector("link[rel=canonical]").href;
  let showingSample = true;

  // The importer infers causes. Only pass bounded counts to the drawing code.
  function readSummary(raw) {
    const data = JSON.parse(raw);
    if (data?.dry_run !== true || !count(data.calls) || !count(data.sessions)
        || data.sessions > data.calls || !Array.isArray(data.cache_rebuilds)
        || data.cache_rebuilds.length > causes.length) throw Error("format");
    const counts = causes.map(() => 0), seen = new Set();
    for (const row of data.cache_rebuilds) {
      const i = causes.findIndex(([key]) => key === row?.cause);
      if (i < 0 || seen.has(i) || !count(row.count)) throw Error("cause");
      seen.add(i);
      counts[i] = row.count;
    }
    if (total(counts) > data.calls) throw Error("total");
    return {calls: data.calls, sessions: data.sessions, counts};
  }

  function print(text, x, y, font, color = ink, width = 940, align = "left") {
    ctx.fillStyle = color;
    ctx.textAlign = align;
    ctx.font = font;
    ctx.fillText(text, x, y, width);
  }
  function rule(y, dashed = false) {
    ctx.save();
    ctx.strokeStyle = dashed ? "#748176" : ink;
    ctx.lineWidth = dashed ? 3 : 5;
    if (dashed) ctx.setLineDash([14, 12]);
    ctx.beginPath();
    ctx.moveTo(72, y);
    ctx.lineTo(1008, y);
    ctx.stroke();
    ctx.restore();
  }
  function paper() {
    ctx.clearRect(0, 0, ticket.width, ticket.height);
    ctx.fillStyle = "#fffdf4";
    ctx.beginPath();
    ctx.moveTo(0, 0);
    for (let x = 0; x < 1080; x += 30) {
      ctx.lineTo(x + 15, 15);
      ctx.lineTo(x + 30, 0);
    }
    ctx.lineTo(1080, 1350);
    for (let x = 1080; x > 0; x -= 30) {
      ctx.lineTo(x - 15, 1335);
      ctx.lineTo(x - 30, 1350);
    }
    ctx.closePath();
    ctx.fill();
  }
  function qr() {
    // Fixed public URL, with a four-module quiet zone on each side.
    const size = 5 * (stamp.length + 8), x = 1008 - size, y = 1291 - size;
    ctx.fillStyle = "#fff";
    ctx.fillRect(x, y, size, size);
    ctx.fillStyle = "#131f1b";
    stamp.forEach((row, r) => {
      for (let c = 0; c < row.length; c++) {
        if (row[c] === "1") ctx.fillRect(x + (c + 4) * 5, y + (r + 4) * 5, 5, 5);
      }
    });
  }
  function draw({calls, sessions, counts}, demo) {
    showingSample = demo;
    const range = windows[period.value][1], rebuilds = total(counts);
    paper();
    print("SESSION RECEIPT", 72, 109, "bold 37px " + mono, green);
    print(range, 1008, 109, "bold 37px " + mono, green, 410, "right");
    rule(146);
    print("Claude Code", 68, 278, "italic 116px Georgia, serif", ink, demo ? 645 : 900);
    if (demo) {
      ctx.save();
      ctx.translate(881, 238);
      ctx.rotate(-0.11);
      ctx.strokeStyle = rust;
      ctx.lineWidth = 6;
      ctx.strokeRect(-119, -49, 238, 98);
      print("SAMPLE", 0, 18, "bold 53px " + mono, rust, 210, "center");
      ctx.restore();
    }
    rule(339, true);
    const rows = [["API calls", calls], ["Sessions", sessions], ["Cache rebuilds", rebuilds]];
    rows.forEach(([label, value], i) => {
      const y = 435 + 100 * i;
      print(label, 72, y, "51px " + mono, ink, 437);
      print(fmt(value), 1008, y, "bold 71px " + mono, i === 2 ? green : ink, 475, "right");
    });
    let left = 72;
    ctx.fillStyle = "#e7e7db";
    ctx.fillRect(left, 688, 936, 51);
    counts.forEach((n, i) => {
      if (!n) return;
      const width = 936 * n / rebuilds;
      ctx.fillStyle = causes[i][2];
      ctx.fillRect(left, 688, width, 51);
      left += width;
    });
    print("LIKELY CAUSES", 72, 823, "bold 36px " + mono, green);
    counts.forEach((n, i) => {
      const x = 72 + (i % 2) * 481, y = i < 2 ? 906 : 990;
      ctx.fillStyle = causes[i][2];
      ctx.fillRect(x, y - 27, 27, 27);
      const value = fmt(n), col = Math.min(207, Math.max(60, value.length * 24));
      print(causes[i][1], x + 43, y, "40px " + mono, ink, 395 - col);
      print(value, x + 450, y, "bold 42px " + mono, ink, col, "right");
    });
    rule(1053, true);
    print("llmtap", 72, 1161, "bold 74px Georgia, serif", green);
    print("Make your own receipt", 72, 1226, "38px " + mono);
    print(url.replace("https://", ""), 72, 1278, "30px " + mono, green, 704);
    qr();
    ticket.setAttribute("aria-label", [
      (demo ? "Sample " : "") + "Claude Code receipt, " + range,
      ...rows.map(([label, value]) => label + " " + fmt(value)),
      "Likely causes", ...counts.map((n, i) => causes[i][1] + " " + fmt(n))
    ].join(". "));
    get("download").textContent = demo ? "Save sample PNG" : "Save my PNG";
    document.querySelector(".finding").hidden = demo;
    if (!demo) {
      const largest = Math.max(...counts);
      const tips = [
        "Long pauses can outlast the cache. Compare two requests made a few seconds apart before changing your prompt.",
        "Compaction replaces older messages with a summary. Check whether the rebuilds line up with long conversations.",
        "Changing models can break cache reuse. Check a session where you kept the same model throughout.",
        "The logs can't show which text changed. Compare two prompts and look for a timestamp or request ID near the top."
      ];
      get("tip").textContent = largest === 0
        ? "No rebuilds matched the counting rules. A session with a single call has no earlier request to compare."
        : tips[counts.indexOf(largest)];
    }
  }
  function error(message = "") {
    get("alert").textContent = message;
    get("alert").hidden = !message;
    input.setAttribute("aria-invalid", String(Boolean(message)));
  }
  function reset() {
    const [since, , title] = windows[period.value];
    document.querySelector("h1").firstChild.nodeValue = title;
    get("cmd").textContent = "uvx --from llmtap-proxy llmtap import --dry-run --db :memory: --since " + since + " --json";
    input.value = "";
    error();
    get("status").textContent = "";
    get("download").disabled = false;
    draw(sample, true);
  }
  period.addEventListener("change", reset);
  get("reset").addEventListener("click", () => { reset(); input.focus(); });
  input.addEventListener("input", () => {
    error();
    if (!showingSample) draw(sample, true);
    get("download").disabled = input.value.trim().length > 0;
    get("status").textContent = "";
  });
  get("make").addEventListener("click", () => {
    let data;
    try { data = readSummary(input.value); }
    catch {
      error("Paste the full JSON from the command above. Raw session logs won't work here.");
    } finally {
      input.value = "";
    }
    if (!data || !data.calls) {
      if (data) error("No calls found. Try a longer period or run the command on the computer you used for Claude Code.");
      draw(sample, true);
      get("download").disabled = true;
      get("status").textContent = "";
      input.focus();
      return;
    }
    error();
    draw(data, false);
    get("download").disabled = false;
    get("status").textContent = "Your receipt is ready. Check the dates before sharing.";
    get("paper").focus({preventScroll: true});
    get("paper").scrollIntoView({block: "nearest"});
  });
  get("download").addEventListener("click", () => {
    const a = document.createElement("a");
    a.href = ticket.toDataURL("image/png");
    a.download = "llmtap-" + (showingSample ? "sample-" : "") + period.value + ".png";
    a.click();
  });
  async function copy(button, text) {
    const label = button.textContent;
    button.disabled = true;
    try {
      await navigator.clipboard.writeText(text);
      button.textContent = "Copied";
    } catch {
      const range = document.createRange();
      const field = button.id === "copy" ? get("cmd") : get("status");
      if (field.id === "status") field.textContent = url;
      range.selectNodeContents(field);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = "Copy selection";
    }
    setTimeout(() => { button.textContent = label; button.disabled = false; }, 1650);
  }
  get("copy").addEventListener("click", () => copy(get("copy"), get("cmd").textContent));
  get("link").addEventListener("click", () => copy(get("link"), url));
  reset();
})();
