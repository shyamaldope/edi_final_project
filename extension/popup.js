/*
 * Popup: code -> plan for THIS page (from our API) -> dry run in the page -> Fill on
 * the student's click -> report -> Undo. One page at a time. The plan is kept only in
 * this popup's memory and dropped after the fill; only the undo record stays until
 * the popup closes. Nothing is sent anywhere except our own API.
 */
"use strict";

var API = "http://localhost:8000";
var plan = null;
var undoRecord = null;
var tabId = null;

function $(id) { return document.getElementById(id); }
function log(line) { $("log").textContent += new Date().toLocaleTimeString() + " " + line + "\n"; }

function list(title, items, cls, show) {
  if (!items.length) return "";
  return "<p class='" + cls + "'><b>" + title + " (" + items.length + ")</b></p><ul>" +
    items.map(function (i) { return "<li>" + show(i) + "</li>"; }).join("") + "</ul>";
}
function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

async function inPage(fn, args) {
  await chrome.scripting.executeScript({ target: { tabId: tabId }, files: ["fill.js"] });
  var out = await chrome.scripting.executeScript({
    target: { tabId: tabId },
    func: function (name, a) { return globalThis.SchemeAutofill[name].apply(null, a); },
    args: [fn, args],
  });
  return out[0].result;
}

$("check").addEventListener("click", async function () {
  $("result").innerHTML = ""; $("fill").hidden = true; $("undo").hidden = true;
  var tab = (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
  tabId = tab.id;
  var res = await fetch(API + "/api/fill", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code: $("code").value.trim().toUpperCase(), url: tab.url }),
  });
  $("code").value = "";
  if (!res.ok) { $("result").textContent = "Code not valid or expired. Get a new code in the app."; log("plan refused " + res.status); return; }
  plan = await res.json();
  log("plan for page " + plan.page_id + ": " + plan.fill.length + " field(s)" + (plan.reason ? " (" + plan.reason + ")" : ""));
  if (plan.reason) { $("result").textContent = "Nothing to fill on this page: " + plan.reason + ". Use the application sheet instead."; plan = null; return; }
  var dry = await inPage("dryRun", [plan]);
  $("result").innerHTML = (dry.mock ? "<p class='mock'>MOCK PORTAL</p>" : "") +
    list("Will fill", dry.will_fill, "ok", function (w) { return esc(w.form_key) + ": " + esc(w.value); }) +
    list("Will skip (you enter these)", dry.skipped, "skip", function (s) { return esc(s.form_key) + " (" + esc(s.reason) + ")"; });
  $("fill").hidden = dry.will_fill.length === 0;
});

$("fill").addEventListener("click", async function () {
  var report = await inPage("fill", [plan]);
  plan = null; // the draft is dropped from memory after the fill
  undoRecord = report;
  $("fill").hidden = true; $("undo").hidden = report.filled.length === 0;
  $("result").innerHTML = list("Filled (highlighted in green)", report.filled, "ok", function (f) { return esc(f.form_key); }) +
    list("Skipped", report.skipped, "skip", function (s) { return esc(s.form_key) + " (" + esc(s.reason) + ")"; }) +
    "<p>Stopped. Check every field yourself. OTP, CAPTCHA, declarations and Submit are yours.</p>";
  log("filled " + report.filled.length + ", skipped " + report.skipped.length);
});

$("undo").addEventListener("click", async function () {
  var r = await inPage("undo", [undoRecord]);
  undoRecord = null; $("undo").hidden = true;
  log("undo restored " + r.restored + " field(s)");
  $("result").textContent = "Restored " + r.restored + " field(s) to what they were.";
});
