(function () {
  var links = Array.prototype.slice.call(document.querySelectorAll(".nav a"));
  var tools = Array.prototype.slice.call(document.querySelectorAll(".tool"));

  var boards = [
    { el: document.getElementById("prepare"), ids: { prepare: 1, captions: 1, clip: 1, beautify: 1 }, nav: "prepare" },
    { el: document.getElementById("kindle-board"), ids: { kindle: 1 }, nav: "kindle" },
    { el: document.getElementById("book-board"), ids: { book: 1 }, nav: "book" },
  ];

  function show(id, navName) {
    var active = null;
    boards.forEach(function (board) {
      var on = !!board.ids[id];
      board.el.classList.toggle("on", on);
      if (on) active = board;
    });
    tools.forEach(function (section) {
      if (active && active.el.contains(section)) return;
      section.classList.toggle("on", !active && section.id === id);
    });
    var mark = navName || (active ? active.nav : id);
    links.forEach(function (link) {
      link.classList.toggle("on", link.getAttribute("data-tool") === mark);
    });
  }

  var summaryKind = "series";
  var summaryCopy = {
    series: "Rephrases each session into a reading and keeps the original context. Length follows the session. Add the transcripts in class order.",
    qlu: "The card stays within 75 words. The Read more covers every teaching and stays between 1200 and 1500 words. The welcome, the guided meditation, and the closing questions stay out.",
  };

  function setSummaryKind(kind) {
    summaryKind = kind === "qlu" ? "qlu" : "series";
    document.getElementById("series-sub").textContent = summaryCopy[summaryKind];
  }

  function qluHash(id) {
    return id === "qlu" || id === "streams";
  }

  function firstOfMonth() {
    var now = new Date();
    var month = String(now.getMonth() + 1).padStart(2, "0");
    return now.getFullYear() + "-" + month + "-01";
  }

  function applyGroup(group) {
    var name = group === "qlu" ? "qlu" : "pssm";
    document.querySelectorAll(".groups button").forEach(function (button) {
      var on = button.getAttribute("data-group") === name;
      button.classList.toggle("on", on);
      button.setAttribute("aria-selected", on ? "true" : "false");
    });
    document.querySelectorAll(".menu").forEach(function (menu) {
      menu.hidden = menu.getAttribute("data-group") !== name;
    });
  }

  function fromHash() {
    var id = (location.hash || "#prepare").slice(1);
    if (id === "qlu") {
      applyGroup("qlu");
      show("series", "qlu");
      setSummaryKind("qlu");
      return;
    }
    if (id === "streams") {
      applyGroup("qlu");
      show("streams");
      return;
    }
    applyGroup("pssm");
    if (!document.getElementById(id)) id = "prepare";
    show(id);
    if (id === "series") setSummaryKind("series");
  }

  links.forEach(function (link) {
    link.addEventListener("click", function () {
      var name = link.getAttribute("data-tool");
      if (qluHash(name)) {
        applyGroup("qlu");
        show(name === "qlu" ? "series" : name, name);
        if (name === "qlu") setSummaryKind("qlu");
        return;
      }
      applyGroup("pssm");
      show(name);
      if (name === "series") setSummaryKind("series");
    });
  });
  document.querySelectorAll(".groups button").forEach(function (button) {
    button.addEventListener("click", function () {
      var group = button.getAttribute("data-group");
      var id = (location.hash || "").slice(1);
      if (group === "qlu") {
        if (qluHash(id)) fromHash();
        else location.hash = "#streams";
        return;
      }
      if (qluHash(id) || !location.hash) location.hash = "#prepare";
      else fromHash();
    });
  });
  window.addEventListener("hashchange", fromHash);
  fromHash();
  var sinceInput = document.getElementById("qlu-since");
  if (sinceInput && !sinceInput.value) sinceInput.value = firstOfMonth();
  document.getElementById("qlu-scan-form").addEventListener("submit", function (event) {
    event.preventDefault();
    var form = event.currentTarget;
    var since = document.getElementById("qlu-since").value;
    if (!since) {
      setStatus(form, "Choose a date.", "err");
      return;
    }
    var button = form.querySelector("button");
    button.disabled = true;
    var started = Date.now();
    function paint() {
      setStatus(form, "Scanning live streams, then writing a coverage reading and a 1200–1500 reading… " + clock(Date.now() - started));
    }
    paint();
    var timer = setInterval(paint, 1000);
    fetch("/api/qlu-month", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ since: since }),
    })
      .then(function (response) { return response.json(); })
      .then(function (data) {
        if (!data.ok) throw new Error(data.error || "The readings could not be written.");
        setStatus(form, (data.message || "Download started.") + " ", "ok");
        var link = document.createElement("a");
        link.href = data.downloadUrl;
        link.download = data.filename;
        link.textContent = "Download " + data.filename;
        form.querySelector(".status").appendChild(link);
      })
      .catch(function (error) {
        setStatus(form, error.message || "The readings could not be written.", "err");
      })
      .then(function () {
        clearInterval(timer);
        button.disabled = false;
      });
  });

  function setStatus(form, message, kind) {
    var status = form.querySelector(".status");
    status.textContent = message || "";
    status.className = "status" + (kind ? " " + kind : "");
  }

  function bytesFromBase64(value) {
    var binary = atob(value);
    var bytes = new Uint8Array(binary.length);
    for (var index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
    return bytes;
  }

  function download(name, content, type) {
    var blob = new Blob([content], { type: type });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  function saveFiles(files) {
    (files || []).forEach(function (file) {
      if (file.docx) download(file.filename, bytesFromBase64(file.docx), "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
      else if (file.html) download(file.filename, file.html, "text/html;charset=utf-8");
      else if (file.text) download(file.filename, file.text, "text/plain;charset=utf-8");
    });
  }

  var held = null;
  var clipped = null;

  function clipSourceFile() {
    var input = document.getElementById("clip-file");
    return input.files && input.files.length ? input.files[0] : null;
  }

  function paintHeld() {
    var clipNote = document.getElementById("clip-held");
    var clipPicked = !!clipSourceFile();
    if (!held || clipPicked) {
      clipNote.hidden = true;
      clipNote.textContent = "";
    } else {
      clipNote.hidden = false;
      clipNote.textContent = "Using " + held.name;
    }
    var beauNote = document.getElementById("beau-held");
    var beauPicked = document.getElementById("beau-file").files.length;
    var beauName = clipped
      ? clipped.name
      : (clipSourceFile() ? clipSourceFile().name : (held ? held.name : ""));
    if (beauPicked || !beauName) {
      beauNote.hidden = true;
      beauNote.textContent = "";
      return;
    }
    beauNote.hidden = false;
    beauNote.textContent = "Using " + beauName;
  }

  function forgetClip() {
    if (!clipped) return;
    clipped = null;
    paintHeld();
  }

  document.getElementById("clip-file").addEventListener("change", function () {
    forgetClip();
    paintHeld();
  });
  document.getElementById("beau-file").addEventListener("change", paintHeld);
  document.getElementById("clip-ranges").addEventListener("input", forgetClip);
  document.getElementById("clip-ranges").addEventListener("click", function (event) {
    if (event.target.closest && event.target.closest(".step")) forgetClip();
  });

  document.getElementById("captions").querySelector("form").addEventListener("submit", function (event) {
    event.preventDefault();
    var form = event.currentTarget;
    var video = document.getElementById("cap-video").value.trim();
    var playlist = document.getElementById("cap-playlist").value.trim();
    var preview = form.querySelector(".preview");
    if (!video && !playlist) {
      setStatus(form, "Enter a video or a playlist.", "err");
      return;
    }
    var button = form.querySelector("button");
    button.disabled = true;
    setStatus(form, playlist ? "Downloading playlist…" : "Downloading…");
    preview.style.display = "none";
    fetch("/api/captions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        video: video,
        playlist: playlist,
        lang: document.getElementById("cap-lang").value,
        engine: document.getElementById("cap-engine").value,
      }),
    })
      .then(function (response) { return response.json(); })
      .then(function (data) {
        if (!data.ok) throw new Error(data.error || "The captions could not be downloaded.");
        setStatus(form, data.message + " ", "ok");
        var link = document.createElement("a");
        link.href = data.downloadUrl;
        link.download = data.filename;
        link.textContent = "Download " + data.filename;
        form.querySelector(".status").appendChild(link);
        clipped = null;
        if (data.preview) {
          preview.style.display = "block";
          preview.textContent = data.preview;
          return fetch(data.downloadUrl).then(function (fileResponse) {
            if (!fileResponse.ok) throw new Error("The captions were saved, but this page could not read them.");
            return fileResponse.text();
          }).then(function (text) {
            held = { name: data.filename, text: text };
            paintHeld();
          });
        }
        held = null;
        clipped = null;
        paintHeld();
      })
      .catch(function (error) {
        setStatus(form, error.message || "The captions could not be downloaded.", "err");
      })
      .then(function () { button.disabled = false; });
  });

  function clock(ms) {
    var sec = Math.max(0, Math.floor(ms / 1000));
    var minutes = Math.floor(sec / 60);
    var seconds = sec % 60;
    return minutes + ":" + (seconds < 10 ? "0" : "") + seconds;
  }

  function syncRangeButtons(block) {
    var rows = block.querySelectorAll(".range");
    Array.prototype.forEach.call(rows, function (row) {
      row.querySelector(".step.minus").disabled = rows.length === 1;
    });
  }

  function makeRange(block, start, end) {
    var row = document.createElement("div");
    row.className = "range";
    var startInput = document.createElement("input");
    startInput.type = "text";
    startInput.setAttribute("data-start", "");
    startInput.placeholder = "0:00";
    startInput.autocomplete = "off";
    startInput.setAttribute("aria-label", "Start time");
    startInput.value = start || "";
    var endInput = document.createElement("input");
    endInput.type = "text";
    endInput.setAttribute("data-end", "");
    endInput.placeholder = "end";
    endInput.autocomplete = "off";
    endInput.setAttribute("aria-label", "End time");
    endInput.value = end || "";
    var plus = document.createElement("button");
    plus.type = "button";
    plus.className = "step plus";
    plus.textContent = "+";
    plus.setAttribute("aria-label", "Add a start and end");
    plus.addEventListener("click", function () {
      row.insertAdjacentElement("afterend", makeRange(block, "", ""));
      syncRangeButtons(block);
    });
    var minus = document.createElement("button");
    minus.type = "button";
    minus.className = "step minus";
    minus.textContent = "\u2212";
    minus.setAttribute("aria-label", "Remove this start and end");
    minus.addEventListener("click", function () {
      if (block.querySelectorAll(".range").length === 1) return;
      row.remove();
      syncRangeButtons(block);
    });
    row.appendChild(startInput);
    row.appendChild(endInput);
    row.appendChild(plus);
    row.appendChild(minus);
    return row;
  }

  function readSeriesRanges(list) {
    return Array.prototype.map.call(list.querySelectorAll(".file-times"), function (block) {
      return Array.prototype.map.call(block.querySelectorAll(".range"), function (row) {
        return {
          start: row.querySelector("[data-start]").value.trim(),
          end: row.querySelector("[data-end]").value.trim(),
        };
      });
    });
  }

  function readWindows(block) {
    return Array.prototype.map.call(block.querySelectorAll(".range"), function (row) {
      return {
        start: row.querySelector("[data-start]").value.trim(),
        end: row.querySelector("[data-end]").value.trim(),
      };
    });
  }

  function bindRangeBlock(blockId, hiddenId, formId) {
    var block = document.getElementById(blockId);
    var hidden = document.getElementById(hiddenId);
    block.appendChild(makeRange(block, "", ""));
    syncRangeButtons(block);
    document.getElementById(formId).querySelector("form").addEventListener("submit", function () {
      hidden.value = JSON.stringify(readWindows(block));
    }, true);
  }

  function bindClipTimes() {
    bindRangeBlock("clip-ranges", "clip-ranges-json", "clip");
  }

  function syncMoveButtons(list) {
    var blocks = list.querySelectorAll(".file-times");
    Array.prototype.forEach.call(blocks, function (block, index) {
      var up = block.querySelector(".step.up");
      var down = block.querySelector(".step.down");
      if (up) up.disabled = index === 0;
      if (down) down.disabled = index === blocks.length - 1;
    });
  }

  function moveBlock(list, block, direction) {
    var sibling = direction < 0 ? block.previousElementSibling : block.nextElementSibling;
    if (!sibling || !sibling.classList.contains("file-times")) return;
    if (direction < 0) list.insertBefore(block, sibling);
    else list.insertBefore(sibling, block);
    syncMoveButtons(list);
  }

  function bindBookTimes() {
    var input = document.getElementById("book-files");
    var list = document.getElementById("book-ranges");
    var hidden = document.getElementById("book-ranges-json");
    input.addEventListener("change", function () {
      var previous = Array.prototype.map.call(list.querySelectorAll(".file-times"), function (block) {
        return {
          name: block.getAttribute("data-name"),
          file: block._file || null,
          ranges: Array.prototype.map.call(block.querySelectorAll(".range"), function (row) {
            return {
              start: row.querySelector("[data-start]").value,
              end: row.querySelector("[data-end]").value,
            };
          }),
        };
      });
      var kept = previous.slice();
      list.textContent = "";
      Array.prototype.forEach.call(input.files || [], function (file) {
        var match = -1;
        kept.some(function (item, index) {
          if (item.file === file || item.name === file.name) {
            match = index;
            return true;
          }
          return false;
        });
        var saved = match >= 0 ? kept.splice(match, 1)[0].ranges : null;
        var block = document.createElement("div");
        block.className = "file-times";
        block.setAttribute("data-name", file.name);
        block._file = file;
        var head = document.createElement("div");
        head.className = "file-head";
        var title = document.createElement("p");
        title.className = "name";
        title.textContent = file.name;
        var up = document.createElement("button");
        up.type = "button";
        up.className = "step up";
        up.textContent = "\u2191";
        up.setAttribute("aria-label", "Move this transcript up");
        up.addEventListener("click", function () { moveBlock(list, block, -1); });
        var down = document.createElement("button");
        down.type = "button";
        down.className = "step down";
        down.textContent = "\u2193";
        down.setAttribute("aria-label", "Move this transcript down");
        down.addEventListener("click", function () { moveBlock(list, block, 1); });
        head.appendChild(title);
        head.appendChild(up);
        head.appendChild(down);
        block.appendChild(head);
        (saved && saved.length ? saved : [{ start: "", end: "" }]).forEach(function (range) {
          block.appendChild(makeRange(block, range.start, range.end));
        });
        syncRangeButtons(block);
        list.appendChild(block);
      });
      syncMoveButtons(list);
      hidden.value = JSON.stringify(readSeriesRanges(list));
    });
    document.getElementById("book-from").querySelector("form").addEventListener("submit", function () {
      hidden.value = JSON.stringify(readSeriesRanges(list));
    }, true);
  }

  function bindSeriesTimes() {
    var input = document.getElementById("series-files");
    var list = document.getElementById("series-ranges");
    var hidden = document.getElementById("series-ranges-json");
    input.addEventListener("change", function () {
      var previous = Array.prototype.map.call(list.querySelectorAll(".file-times"), function (block) {
        return {
          name: block.getAttribute("data-name"),
          ranges: Array.prototype.map.call(block.querySelectorAll(".range"), function (row) {
            return {
              start: row.querySelector("[data-start]").value,
              end: row.querySelector("[data-end]").value,
            };
          }),
        };
      });
      list.textContent = "";
      Array.prototype.forEach.call(input.files || [], function (file, index) {
        var saved = previous[index] && previous[index].name === file.name ? previous[index].ranges : null;
        var block = document.createElement("div");
        block.className = "file-times";
        block.setAttribute("data-name", file.name);
        var title = document.createElement("p");
        title.className = "name";
        title.textContent = file.name;
        block.appendChild(title);
        (saved && saved.length ? saved : [{ start: "", end: "" }]).forEach(function (range) {
          block.appendChild(makeRange(block, range.start, range.end));
        });
        syncRangeButtons(block);
        list.appendChild(block);
      });
      hidden.value = JSON.stringify(readSeriesRanges(list));
    });
    document.getElementById("series-files").form.addEventListener("submit", function () {
      hidden.value = JSON.stringify(readSeriesRanges(list));
    }, true);
  }

  function bindUpload(sectionId, url, busy, withWords, useHeld) {
    var section = document.getElementById(sectionId);
    var fileInput = section.querySelector('input[type="file"]');
    var form = fileInput && fileInput.form ? fileInput.form : section.querySelector("form");
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var form = event.currentTarget;
      var input = form.querySelector('input[type="file"]');
      var file = input.files && input.files.length ? input.files[0] : null;
      var shared = null;
      var outsideFile = false;
      if (sectionId === "beautify" && !file) {
        if (clipped) shared = clipped;
        else if (clipSourceFile()) {
          file = clipSourceFile();
          outsideFile = true;
        } else if (held) shared = held;
      } else if (!file && useHeld && held) {
        shared = held;
      }
      if (!file && !shared) {
        setStatus(form, "Choose a file.", "err");
        return;
      }
      var button = form.querySelector('button[type="submit"]');
      button.disabled = true;
      var ready = withWords
        ? (file ? file.text() : Promise.resolve(shared.text)).then(function (text) {
            var words = text.trim() ? text.trim().split(/\s+/).length : 0;
            return words ? words.toLocaleString() + " words. " : "";
          })
        : Promise.resolve("");
      ready.then(function (prefix) {
        var started = Date.now();
        function paint() {
          setStatus(form, prefix + busy + " " + clock(Date.now() - started));
        }
        paint();
        var timer = setInterval(paint, 1000);
        var body = new FormData(form);
        if (sectionId === "book-from") {
          body.delete("files");
          Array.prototype.forEach.call(document.querySelectorAll("#book-ranges .file-times"), function (block) {
            if (block._file) body.append("files", block._file, block._file.name);
          });
        }
        if (shared || outsideFile) body.delete("file");
        if (shared) {
          body.append("file", new Blob([shared.text], { type: "text/plain;charset=utf-8" }), shared.name);
        } else if (outsideFile) {
          body.append("file", file, file.name);
        }
        var target = typeof url === "function" ? url() : url;
        fetch(target, { method: "POST", body: body })
          .then(function (response) { return response.json(); })
          .then(function (data) {
            if (!data.ok) throw new Error(data.error || "The tool could not finish.");
            saveFiles(data.files);
            if (sectionId === "clip") {
              var piece = (data.files || [])[0];
              var limited = Array.prototype.some.call(document.querySelectorAll("#clip-ranges [data-start], #clip-ranges [data-end]"), function (field) {
                return field.value.trim();
              });
              clipped = limited && piece && piece.text ? { name: piece.filename, text: piece.text } : null;
              paintHeld();
            }
            setStatus(form, (data.message || "Download started.") + " " + clock(Date.now() - started), "ok");
          })
          .catch(function (error) {
            setStatus(form, error.message || "The tool could not finish.", "err");
          })
          .then(function () {
            clearInterval(timer);
            button.disabled = false;
          });
      });
    });
  }

  bindUpload("clip", "/api/clip", "Clipping…", false, true);
  bindUpload("beautify", "/api/beautify", "Writing the reading…", true, true);
  bindClipTimes();
  bindSeriesTimes();
  bindUpload("series", function () {
    return summaryKind === "qlu" ? "/api/qlu" : "/api/series";
  }, "Summarizing…");
  bindRangeBlock("kindle-from-ranges", "kindle-from-ranges-json", "kindle-from");
  bindUpload("kindle", "/api/kindle", "Shaping the reading…");
  bindUpload("kindle-from", "/api/kindle-from", "Clipping, beautifying, then writing the Kindle reading…", true);
  bindBookTimes();
  bindUpload("book", "/api/kindle-book", "Writing the book…");
  bindUpload("book-from", "/api/kindle-book-from", "Clipping, beautifying, then writing the book…", true);
  bindUpload("translate", "/api/translate", "Translating…");
})();
