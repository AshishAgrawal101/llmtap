"use strict";

// All input stays in the current document. Links can select only a built-in example.
const get = id => document.getElementById(id);
const fields = [get("a"), get("b")];
const examples = {
  clock: {
    prefix: ["Current time: 14:02", "Current time: 14:07"],
    body: "Review acme/billing changes.\nRead the failing test first.\nRun pytest -q after edits.\nExplain any rounding changes.",
    hint: "The clock changed before the instructions. Try moving it after them.",
    button: "Move time to end"
  },
  id: {
    prefix: ["Request ID: run_8471", "Request ID: run_9312"],
    body: "Review the attached build log.\nGroup failures by the first failing command.\nFor each group, list the test name and file.\nKeep the original error messages intact.",
    hint: "A new request ID interrupts otherwise identical instructions.",
    button: "Move ID to end"
  },
  space: {
    pair: ["Summarize this incident.\nKeep the timeline in UTC.\nMention the first failed service and recovery time.",
           "Summarize  this incident.\nKeep the timeline in UTC.\nMention the first failed service and recovery time."],
    hint: "The next prompt has an extra space after the first word.",
    button: "Remove extra space"
  },
  append: {
    pair: ["Group these tickets by component.\nKeep each ticket number next to its title.",
           "Group these tickets by component.\nKeep each ticket number next to its title.\n\nTicket 713 · Billing receipt missing"],
    hint: "The previous prompt is intact. The extra message comes after the shared text."
  }
};
const allowed = key => Object.hasOwn(examples, key);
const numeric = n => n.toLocaleString("en-US");
const chars = s => {
  let n = 0;
  for (const ch of s) n++;
  return n;
};
const sentence = n => numeric(n) + (n === 1 ? " character" : " characters");
const selection = get("example");
const defaultCase = location.hash.slice(1).split("-")[0];
let example = allowed(defaultCase) ? defaultCase : "clock";
let editing = false;
let moved = false;
let manual = ["", ""];
let timer;
let frame;

function compare(a, b) {
  // Keep a UTF-16 offset for the editor, but count full Unicode code points for readers.
  let start = 0, common = 0, line = 1, column = 1;
  while (start < a.length && start < b.length) {
    const ch = a.codePointAt(start);
    if (ch !== b.codePointAt(start)) break;
    start += ch > 0xffff ? 2 : 1;
    common++;
    if (ch === 10) { line++; column = 1; } else column++;
  }
  const sizes = [a,b].map(text => common + chars(text.slice(start)));
  const same = a === b;
  const shorter = !same && common === Math.min(...sizes);
  return {start, common, line, column, sizes, same, shorter};
}

function symbol(text, start) {
  if (text.length === start) return "end";
  const ch = String.fromCodePoint(text.codePointAt(start));
  const names = {" ": "space", "\n": "newline", "\t": "tab", "\u00a0": "NBSP", "\u200b":"zero-width space"};
  if (Object.hasOwn(names, ch)) return names[ch];
  if (/[\p{C}\p{M}\p{Z}]/u.test(ch)) return "U+" + ch.codePointAt(0).toString(16).toUpperCase().padStart(4,"0");
  return ch;
}

function mirror(field, start, highlight) {
  const text = field.value;
  const layer = get("mirror-" + field.id);
  layer.replaceChildren();
  if (highlight) {
    const mark = document.createElement("mark");
    const point = text.codePointAt(start);
    const length = point === undefined ? 0 : (point > 0xffff ? 2 : 1);
    if (!length || point === 10) mark.className = "break";
    else mark.textContent = text.slice(start, start + length);
    layer.append(text.slice(0, start), mark, text.slice(start + mark.textContent.length), "\u200b");
  }
  layer.scrollTop = field.scrollTop;
  layer.scrollLeft = field.scrollLeft;
}

function draw() {
  const texts = fields.map(f => f.value);
  const {start,common,line,column,sizes,same,shorter} = compare(...texts);
  const total = Math.max(...sizes);
  const ready = Math.min(...sizes) > 0;
  const sample = examples[example];
  fields.forEach((f,i) => {
    get("len-" + f.id).textContent = numeric(sizes[i]) + (sizes[i] === 1 ? " char" : " chars");
    mirror(f, start, ready && !same);
  });
  get("clear").disabled = get("swap").disabled = !total;
  get("visual").hidden = !ready;
  get("fix").hidden = editing || !sample.button;
  get("jump").hidden = !editing || !ready || same;
  get("share").querySelector("span").textContent = editing ? "Copy tool link" : "Copy example link";
  get("change").replaceChildren();
  if (!ready) {
    get("summary").textContent = "Waiting for " + (total ? "the other prompt" : "two prompts");
    get("hint").textContent = "Paste plain text in both fields. The comparison updates as you type.";
    return;
  }
  get("summary").textContent = (same ? "Identical prompts · " : "Shared prefix · ") + sentence(common);
  if (!same) {
    const marks = texts.map(text => {
      const el = document.createElement("b");
      el.textContent = symbol(text, start);
      return el;
    });
    get("change").append("Line " + numeric(line) + ", column " + numeric(column) + "   ", marks[0], " → ", marks[1]);
  }
  const fraction = common / total;
  get("fill").style.width = (100 * fraction) + "%";
  get("end").textContent = numeric(total);
  const pct = (fraction > 0.999 && fraction < 1) ? ">99.9" :
              (fraction > 0 && fraction < 0.001) ? "<0.1" : numeric(Math.round(fraction * 1000) / 10);
  get("fraction").textContent = pct + "% of the longer prompt";
  let hint = "The prefix ends here. Put reusable instructions before any changing values.";
  if (common === 0) hint = "The very first character differs. Look for leading spaces or a changing header.";
  if (same) hint = "Both texts match. If the cache still misses, check tool definitions, model, minimum length and expiry.";
  if (shorter) hint = "One prompt is the entire beginning of the other. The rest comes after that matching text.";
  if (!editing && !moved) hint = sample.hint;
  if (!editing && moved && sample.prefix) {
    const before = compare(...sample.prefix).common;
    hint = "Both prompts now start with the same instructions. The shared prefix grew from " + numeric(before) + " to " + sentence(common) + ".";
  }
  get("hint").textContent = hint;
  if (sample.button) get("fix").textContent = moved ? "Undo example change" : sample.button;
}

function showDifference() {
  fields.forEach(f => {
    const mark = get("mirror-" + f.id).querySelector("mark");
    if (mark) f.scrollTop = Math.max(0, mark.offsetTop - f.clientHeight / 2);
  });
}

function loadTexts(pair) {
  fields.forEach((f,i) => {f.value = pair[i]; f.scrollTop = 0;});
  draw();
  showDifference();
}

function showExample(key, fixed = false) {
  example = key;
  editing = false;
  moved = fixed && !!examples[key].button;
  selection.value = key;
  const sample = examples[key];
  let pair = sample.pair;
  if (sample.prefix) pair = sample.prefix.map(t => (moved ? [sample.body,t] : [t,sample.body]).join("\n\n"));
  else if (moved) pair = [pair[0],pair[0]];
  loadTexts(pair);
}

function setCustom() {
  editing = true;
  moved = false;
  selection.value = "custom";
}

fields.forEach(f => {
  f.addEventListener("scroll", () => {
    const layer = get("mirror-" + f.id);
    layer.scrollTop = f.scrollTop;
    layer.scrollLeft = f.scrollLeft;
  });
  f.addEventListener("input", () => {
    setCustom();
    manual = fields.map(input => input.value);
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(draw);
  });
});

selection.addEventListener("change", () => {
  if (allowed(selection.value)) showExample(selection.value);
  else { setCustom(); loadTexts(manual); fields[0].focus(); }
});
get("reset").onclick = () => showExample(example);
get("fix").onclick = () => showExample(example, !moved);
get("jump").onclick = showDifference;
get("swap").onclick = () => {
  setCustom();
  manual = fields.map(f => f.value).reverse();
  loadTexts(manual);
};
get("clear").onclick = () => {
  manual = ["", ""];
  setCustom();
  loadTexts(manual);
  fields[0].focus();
};

async function copyValue(value, confirmation) {
  const notice = get("notice");
  clearTimeout(timer);
  try {
    await navigator.clipboard.writeText(value);
    notice.textContent = confirmation;
    timer = setTimeout(() => notice.hidden = true, 3000);
  } catch {
    window.prompt("Select and copy this text", value);
    return;
  }
  notice.hidden = false;
}
const workflows = [...document.querySelectorAll(".choices button")];
function chooseWorkflow(selected) {
  for (const button of workflows) {
    button.setAttribute("aria-pressed", String(button === selected));
    get(button.getAttribute("aria-controls")).hidden = button !== selected;
  }
}
for (const button of workflows) button.onclick = () => chooseWorkflow(button);
function linkedWorkflow() {
  const target = workflows.find(button => location.hash === "#" + button.id);
  if (target) chooseWorkflow(target);
}
linkedWorkflow();
window.addEventListener("hashchange", linkedWorkflow);
for (const button of document.querySelectorAll(".terminal button")) {
  button.onclick = () => copyValue(button.previousElementSibling.textContent, "Command copied");
}
get("share").onclick = () => {
  const url = document.querySelector("link[rel=canonical]").href;
  const fragment = editing ? "" : "#" + example + (moved ? "-fixed" : "");
  copyValue(url + fragment, editing ? "Tool link copied. Your prompts stay here." : "Example link copied");
};
showExample(example, location.hash === "#" + example + "-fixed");
