/* Transcribe Desk - progressive enhancement. Every page still works with JavaScript off. */
(function () {
  "use strict";
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  /* ---------- Saved state (last bucket, file, job, finished steps) ---------- */
  var KEY = "td-state";
  function load() { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; } }
  function save(state) { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* private mode */ } }
  function merge(data) {
    var s = load();
    if (data.reset) { s = {}; }
    ["bucket", "key", "job"].forEach(function (k) { if (data[k]) s[k] = data[k]; });
    if (data.done) { s.done = s.done || []; if (s.done.indexOf(data.done) < 0) s.done.push(data.done); }
    save(s);
    return s;
  }

  var serverData = {};
  try { serverData = JSON.parse($("#remember").textContent) || {}; } catch (e) { /* ignore */ }
  var state = merge(serverData);

  // Mark finished steps in the side track and on the home list
  function paintProgress() {
    (state.done || []).forEach(function (ep) {
      $$('[data-endpoint="' + ep + '"]').forEach(function (el) {
        if (el.classList.contains("done")) return;
        el.classList.add("done");
        var hint = document.createElement("span");
        hint.className = "sr-only"; hint.textContent = " (done)";
        el.appendChild(hint);
      });
    });
  }
  paintProgress();

  // Pre-fill empty fields from the last step
  $$("[data-remember]").forEach(function (input) {
    var value = state[input.dataset.remember];
    if (!input.value && value) input.value = value;
  });
  // Remember what the person typed when they submit
  $$("form").forEach(function (form) {
    form.addEventListener("submit", function () {
      var s = load();
      $$("[data-remember]", form).forEach(function (input) {
        if (input.value.trim()) s[input.dataset.remember] = input.value.trim();
      });
      save(s);
    });
  });

  // Home: "Where you left off"
  var resume = $("#resume");
  if (resume) {
    var items = [];
    if (state.bucket) items.push(['Bucket <code></code>', state.bucket, "Bucket files", "/list-objects?bucket_name="]);
    if (state.job) items.push(['Job <code></code>', state.job, "Get transcript", "/fetch-transcription?auto=1&job_name="]);
    if (items.length) {
      var list = $("#resume-list");
      items.forEach(function (it) {
        var li = document.createElement("li");
        var label = document.createElement("span");
        label.innerHTML = it[0];
        $("code", label).textContent = it[1];
        var a = document.createElement("a");
        a.href = it[3] + encodeURIComponent(it[1]);
        a.textContent = it[2];
        li.appendChild(label); li.appendChild(a); list.appendChild(li);
      });
      resume.hidden = false;
    }
  }

  var reset = $("[data-reset]");
  if (reset) reset.addEventListener("click", function () {
    try { localStorage.removeItem(KEY); } catch (e) { /* ignore */ }
    location.reload();
  });

  /* ---------- Theme and mobile menu ---------- */
  var themeBtn = $("[data-theme-toggle]");
  if (themeBtn) themeBtn.addEventListener("click", function () {
    var root = document.documentElement;
    var dark = root.dataset.theme === "dark" ||
      (root.dataset.theme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("td-theme", root.dataset.theme); } catch (e) { /* ignore */ }
  });

  var menuBtn = $(".menu-btn"), side = $("#side");
  if (menuBtn) menuBtn.addEventListener("click", function () {
    var open = side.classList.toggle("open");
    menuBtn.setAttribute("aria-expanded", String(open));
  });

  /* ---------- Loading state on submit ---------- */
  $$("form[data-loading]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var btn = $('button[type="submit"]', form);
      if (!btn || btn.disabled) return;
      btn.dataset.label = btn.textContent;
      btn.textContent = btn.dataset.loadingText || "Working...";
      btn.setAttribute("aria-busy", "true");
      setTimeout(function () { btn.disabled = true; }, 0); // after the browser reads the form
    });
  });
  // Back/forward cache: restore buttons
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    $$('button[aria-busy="true"]').forEach(function (b) {
      b.disabled = false; b.removeAttribute("aria-busy"); if (b.dataset.label) b.textContent = b.dataset.label;
    });
  });

  /* ---------- Copy buttons ---------- */
  $$("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var target = $(btn.dataset.copy);
      if (!target) return;
      var text = target.textContent;
      var label = $("span", btn);
      function done(ok) {
        var old = label.textContent;
        label.textContent = ok ? "Copied" : "Press Ctrl+C";
        setTimeout(function () { label.textContent = old; }, 1600);
      }
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
      } else {
        var range = document.createRange(); range.selectNodeContents(target);
        var sel = getSelection(); sel.removeAllRanges(); sel.addRange(range);
        var ok = false; try { ok = document.execCommand("copy"); } catch (e) { /* ignore */ }
        done(ok);
      }
    });
  });

  /* ---------- Upload: drag and drop, file summary, progress ---------- */
  var upForm = $("#upload-form");
  if (upForm) {
    var fileInput = $("#file"), zone = $("#dropzone"), picked = $("#picked");
    var progress = $("#progress"), bar = $("#progress-bar"), pct = $("#progress-text"), btn = $("#upload-btn");

    var fmtSize = function (n) {
      if (n < 1024) return n + " B";
      if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
      if (n < 1073741824) return (n / 1048576).toFixed(1) + " MB";
      return (n / 1073741824).toFixed(2) + " GB";
    };
    function showPicked() {
      var f = fileInput.files[0];
      picked.hidden = !f;
      if (f) { $("#picked-name").textContent = f.name; $("#picked-size").textContent = fmtSize(f.size); }
    }
    fileInput.addEventListener("change", showPicked);
    $("#picked-clear").addEventListener("click", function () { fileInput.value = ""; showPicked(); });

    ["dragenter", "dragover"].forEach(function (ev) {
      zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add("drag"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      zone.addEventListener(ev, function () { zone.classList.remove("drag"); });
    });
    zone.addEventListener("drop", function (e) {
      e.preventDefault();
      if (e.dataTransfer.files.length) { fileInput.files = e.dataTransfer.files; showPicked(); }
    });

    function banner(ok, message, nextUrl, nextLabel) {
      var slot = $("#result-slot");
      slot.textContent = "";
      var box = document.createElement("div");
      box.className = "result " + (ok ? "ok" : "error");
      box.setAttribute("role", ok ? "status" : "alert");
      var body = document.createElement("div"); body.className = "result-body";
      var p = document.createElement("p"); p.textContent = message; body.appendChild(p);
      if (nextUrl) {
        var a = document.createElement("a"); a.className = "btn small"; a.href = nextUrl; a.textContent = nextLabel;
        body.appendChild(a);
      }
      box.appendChild(body); slot.appendChild(box);
      slot.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }

    upForm.addEventListener("submit", function (e) {
      if (!window.FormData || !window.XMLHttpRequest) return; // fall back to a normal post
      e.preventDefault();
      if (!fileInput.files.length) { banner(false, "Choose an audio file to upload."); return; }

      var xhr = new XMLHttpRequest();
      xhr.open("POST", upForm.action || location.href);
      xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
      progress.hidden = false; bar.value = 0; pct.textContent = "0%";
      btn.disabled = true; btn.textContent = "Uploading...";

      xhr.upload.onprogress = function (ev) {
        if (!ev.lengthComputable) return;
        var p = Math.round(ev.loaded / ev.total * 100);
        bar.value = p; pct.textContent = p + "%";
      };
      xhr.onload = function () {
        var data;
        try { data = JSON.parse(xhr.responseText); } catch (err) { data = { ok: false, message: "The server sent an unexpected reply. Try again." }; }
        if (data.remember) { state = merge(data.remember); paintProgress(); }
        banner(!!data.ok, data.message, data.next_url, data.next_label);
        if (data.ok) { fileInput.value = ""; showPicked(); }
        progress.hidden = !data.ok ? true : false;
        btn.disabled = false; btn.textContent = "Upload file";
      };
      xhr.onerror = function () {
        banner(false, "Could not reach the server. Check that app.py is still running.");
        progress.hidden = true; btn.disabled = false; btn.textContent = "Upload file";
      };
      xhr.send(new FormData(upForm));
    });
  }

  /* ---------- Bucket file filter ---------- */
  var filter = $("#filter");
  if (filter) filter.addEventListener("input", function () {
    var q = filter.value.trim().toLowerCase(), shown = 0;
    $$("#files tbody tr").forEach(function (tr) {
      var match = $(".key", tr).textContent.toLowerCase().indexOf(q) > -1;
      tr.hidden = !match; if (match) shown++;
    });
    $("#no-match").hidden = shown > 0;
  });

  /* ---------- Translate: byte counter and language swap ---------- */
  var text = $("#text"), counter = $("#byte-count");
  if (text && counter) {
    var enc = window.TextEncoder ? new TextEncoder() : null;
    var update = function () {
      var n = enc ? enc.encode(text.value).length : text.value.length;
      counter.textContent = n.toLocaleString();
      counter.parentNode.classList.toggle("over", n > 10000);
    };
    text.addEventListener("input", update); update();
  }
  var swap = $("#swap");
  if (swap) swap.addEventListener("click", function () {
    var src = $("#source"), tgt = $("#target");
    var from = src.value === "auto" ? "en" : src.value;
    src.value = tgt.value; tgt.value = from;
  });

  /* ---------- Clean up: enable the button only after typing DELETE ---------- */
  var confirmInput = $("#confirm"), clearBtn = $("#clear-btn");
  if (confirmInput && clearBtn) confirmInput.addEventListener("input", function () {
    clearBtn.disabled = confirmInput.value.trim() !== "DELETE";
  });

  /* ---------- Transcript page: re-check automatically while the job runs ---------- */
  var poll = $("[data-poll]");
  if (poll) {
    var left = parseInt(poll.dataset.poll, 10) || 8, count = $("[data-poll-count]", poll);
    var timer = setInterval(function () {
      left -= 1; count.textContent = left;
      if (left <= 0) { clearInterval(timer); $("#fetch-form").requestSubmit(); }
    }, 1000);
    $("[data-poll-cancel]", poll).addEventListener("click", function () { clearInterval(timer); poll.hidden = true; });
  }
})();
