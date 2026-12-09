/*
 * Scheme pre-check autofill assistant: the code that runs IN the portal page.
 * (journey v2 section 6, CLAUDE.md rule 8)
 *
 * It only ever:
 *   dryRun(plan)  - says what it WOULD fill and what it would skip, changes nothing;
 *   fill(plan)    - fills those fields, highlights them, and returns an undo record;
 *   undo(record)  - puts every filled field back to its previous value.
 * Then it stops. It never clicks anything, never submits, never ticks a checkbox.
 *
 * Hard exclusions, checked here again even though the server never sends them:
 * password / OTP / CAPTCHA / Aadhaar number / bank account / mobile / IFSC /
 * declaration / signature fields, every checkbox, file and hidden input, and every
 * button (Save, Submit, Final submit). A field that cannot be matched with
 * confidence is skipped and reported, never guessed.
 *
 * Plain script (no modules) so the extension can inject it with
 * chrome.scripting.executeScript, and the tests can load it into a page.
 */
(function () {
  "use strict";

  var EXCLUDED_WORDS =
    /password|passwd|passcode|(?:^|[^a-z])otp|otp(?:$|[^a-z])|captcha|aadha+r|\buid(?:ai)?\b|acc(?:ount)?[\s_-]*(?:no|num)|bank[\s_-]*acc|ifsc|mobile|phone|declar|signature|consent|submit/i;
  // Buttons, checkboxes and password inputs are refused by element type below, so
  // "Save" and "Final submit" need no word. Plain "pass" is not used: it would also
  // refuse "Passed SSC" and "passing year".
  var EXCLUDED_TYPES = ["password", "hidden", "file", "checkbox", "radio", "submit", "button", "image", "reset"];
  var MARK = "data-scheme-autofilled";

  function labelText(el) {
    var parts = [];
    if (el.id) {
      var forLabel = el.ownerDocument.querySelector('label[for="' + el.id + '"]');
      if (forLabel) parts.push(forLabel.textContent || "");
    }
    var wrap = el.closest("label");
    if (wrap) parts.push(wrap.textContent || "");
    return parts.join(" ");
  }

  /** Why this element must never be touched, or null. */
  function exclusion(el) {
    var tag = el.tagName.toLowerCase();
    if (tag === "button") return "button";
    if (tag !== "input" && tag !== "select" && tag !== "textarea") return "not_a_field";
    var type = (el.getAttribute("type") || "text").toLowerCase();
    if (EXCLUDED_TYPES.indexOf(type) !== -1) return "excluded_type";
    var text = [el.id, el.getAttribute("name"), el.getAttribute("autocomplete"), labelText(el)].join(" ");
    if (EXCLUDED_WORDS.test(text)) return "excluded_field";
    if (el.disabled || el.readOnly) return "read_only";
    return null;
  }

  function matchOption(select, item) {
    var want = String(item.text).trim().toLowerCase();
    var raw = String(item.value).trim().toLowerCase();
    var found = null;
    for (var i = 0; i < select.options.length; i++) {
      var opt = select.options[i];
      if (!opt.value) continue; // "--Select--"
      var text = (opt.textContent || "").trim().toLowerCase();
      if (text === want || opt.value.trim().toLowerCase() === raw) {
        if (found) return null; // two matches: not confident
        found = opt;
      }
    }
    return found;
  }

  /** What the value would become, or a skip reason. */
  function resolve(doc, item) {
    var els = doc.querySelectorAll(item.selector);
    if (els.length === 0) return { skip: "not_found" };
    if (els.length > 1) return { skip: "ambiguous" };
    var el = els[0];
    var why = exclusion(el);
    if (why) return { skip: why };
    if (el.tagName.toLowerCase() === "select") {
      var opt = matchOption(el, item);
      if (!opt) return { skip: "no_matching_option" };
      return { el: el, value: opt.value, shown: (opt.textContent || "").trim() };
    }
    var value = item.control === "date" || item.control === "number" ? String(item.value) : String(item.text);
    return { el: el, value: value, shown: value };
  }

  function dryRun(plan, doc) {
    doc = doc || document;
    var will = [];
    var skipped = (plan.skipped || []).map(function (s) {
      return { form_key: s.form_key, reason: s.reason };
    });
    (plan.fill || []).forEach(function (item) {
      var r = resolve(doc, item);
      if (r.skip) skipped.push({ form_key: item.form_key, reason: r.skip });
      else will.push({ form_key: item.form_key, selector: item.selector, value: r.shown, previous: r.el.value });
    });
    return { mock: !!plan.mock, will_fill: will, skipped: skipped };
  }

  function setValue(el, value) {
    el.value = value;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function fill(plan, doc) {
    doc = doc || document;
    var filled = [];
    var skipped = (plan.skipped || []).slice();
    (plan.fill || []).forEach(function (item) {
      var r = resolve(doc, item);
      if (r.skip) {
        skipped.push({ form_key: item.form_key, reason: r.skip });
        return;
      }
      filled.push({ form_key: item.form_key, selector: item.selector, previous: r.el.value, value: r.shown });
      setValue(r.el, r.value);
      r.el.setAttribute(MARK, item.form_key);
      r.el.style.outline = "3px solid #16a34a";
    });
    return { filled: filled, skipped: skipped };
  }

  function undo(record, doc) {
    doc = doc || document;
    var restored = 0;
    (record.filled || []).forEach(function (f) {
      var el = doc.querySelector(f.selector);
      if (!el || el.getAttribute(MARK) !== f.form_key) return;
      setValue(el, f.previous);
      el.removeAttribute(MARK);
      el.style.outline = "";
      restored++;
    });
    return { restored: restored };
  }

  var api = { dryRun: dryRun, fill: fill, undo: undo, exclusion: exclusion };
  if (typeof globalThis !== "undefined") globalThis.SchemeAutofill = api;
})();
