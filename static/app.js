(function () {
  const form = document.getElementById("report-form");
  if (!form) return;

  const desc = document.getElementById("description");
  const count = document.getElementById("desc-count");
  const errorBox = document.getElementById("form-error");
  const resultCard = document.getElementById("result-card");
  const submitBtn = document.getElementById("submit-btn");
  const loadingState = document.getElementById("loading-state");

  function updateCount() {
    count.textContent = desc.value.length + " characters (minimum 10)";
    count.classList.toggle("hint-warn", desc.value.length > 0 && desc.value.length < 10);
  }
  desc.addEventListener("input", updateCount);
  updateCount();

  const geoBtn = document.getElementById("geo-btn");
  const geoStatus = document.getElementById("geo-status");
  geoBtn.addEventListener("click", function () {
    if (!navigator.geolocation) {
      geoStatus.textContent = "Geolocation is not supported by this browser.";
      return;
    }
    geoStatus.textContent = "Locating...";
    navigator.geolocation.getCurrentPosition(
      function (pos) {
        document.getElementById("latitude").value = pos.coords.latitude.toFixed(6);
        document.getElementById("longitude").value = pos.coords.longitude.toFixed(6);
        geoStatus.textContent = "Location captured.";
      },
      function () {
        geoStatus.textContent = "Could not get location; enter coordinates manually.";
      },
      { timeout: 10000 }
    );
  });

  function badge(cls, text) {
    return '<span class="badge ' + cls + '">' + text + "</span>";
  }

  function setLoading(on) {
    submitBtn.disabled = on;
    submitBtn.classList.toggle("hidden", on);
    loadingState.classList.toggle("hidden", !on);
    if (on) {
      resultCard.classList.add("hidden");
      errorBox.classList.add("hidden");
    }
  }

  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    if (desc.value.trim().length < 10) {
      errorBox.textContent = "Please describe the problem in at least 10 characters.";
      errorBox.classList.remove("hidden");
      desc.focus();
      return;
    }
    setLoading(true);
    try {
      const resp = await fetch("/api/reports", { method: "POST", body: new FormData(form) });
      let data;
      try {
        data = await resp.json();
      } catch (_) {
        throw new Error("Server is unreachable. Please try again in a moment.");
      }
      if (!resp.ok || !data.ok) {
        throw new Error(data.error || "Submission failed. Please try again.");
      }
      renderResult(data);
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.classList.remove("hidden");
    } finally {
      setLoading(false);
    }
  });

  function providerLabel(a) {
    if (!a.provider || a.provider === "heuristics") {
      return '<span class="prov-chip prov-offline">Offline auto-analysis</span>';
    }
    let label = "AI triage via " + a.provider.charAt(0).toUpperCase() + a.provider.slice(1);
    if (a.fallback_used) label += " (failover)";
    return '<span class="prov-chip prov-ai">' + label + "</span>";
  }

  function renderResult(data) {
    const a = data.analysis;
    let html =
      '<div class="success-check" aria-hidden="true"><svg viewBox="0 0 52 52"><circle cx="26" cy="26" r="24" fill="none"/><path fill="none" d="M14 27l8 8 16-16"/></svg></div>' +
      "<h2>Report submitted</h2>" +
      "<p>Keep your report ID to follow progress:</p>" +
      '<div class="result-code-row"><span class="result-code">' + data.code + "</span>" +
      '<button type="button" class="copy-btn btn btn-secondary btn-small" data-copy="' + data.code + '">Copy</button></div>';

    html +=
      '<div class="triage-box">' +
      '<div class="triage-head">' + providerLabel(a) + "</div>" +
      '<dl class="triage-grid">' +
      "<div><dt>Category</dt><dd>" + escapeHtml(a.category) + "</dd></div>" +
      "<div><dt>Severity</dt><dd>" + badge("severity-" + a.severity.toLowerCase(), a.severity) +
      " <span class='muted small'>(" + a.severity_score + "/10)</span></dd></div>" +
      "<div><dt>Routed to</dt><dd>" + escapeHtml(a.department || "Pending review") + "</dd></div>" +
      "</dl>" +
      '<p class="triage-summary">' + escapeHtml(a.summary) + "</p>" +
      (a.recommended_action
        ? '<p class="triage-action"><strong>Recommended next step:</strong> ' + escapeHtml(a.recommended_action) + "</p>"
        : "") +
      "</div>";

    if ((a.notes || []).length) {
      html += '<ul class="hint triage-notes">' + a.notes.map(function (n) { return "<li>" + escapeHtml(n) + "</li>"; }).join("") + "</ul>";
    }

    if ((data.duplicate_suggestions || []).length) {
      html += '<div class="dup-warning"><strong>Possible duplicate:</strong> similar open report' +
        (data.duplicate_suggestions.length > 1 ? "s were" : " was") + " found: " +
        data.duplicate_suggestions.map(function (d) {
          return d.code + " (" + Math.round(d.score * 100) + "% match)";
        }).join(", ") +
        ". An administrator will confirm whether they are duplicates.</div>";
    }

    html +=
      '<div class="what-next"><strong>What happens next?</strong> City staff review your report and move it ' +
      "through Under Review, In Progress, and Resolved. Check anytime:</div>" +
      '<div class="result-actions">' +
      '<a class="btn btn-primary" href="' + data.track_url + '">Track this report</a>' +
      '<button type="button" class="btn btn-secondary" id="reset-form">File another report</button></div>';

    resultCard.innerHTML = html;
    resultCard.classList.remove("hidden");
    setTimeout(function () {
      resultCard.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 80);

    const copyBtn = resultCard.querySelector(".copy-btn");
    copyBtn.addEventListener("click", function () {
      const code = copyBtn.getAttribute("data-copy");
      const done = function () {
        copyBtn.textContent = "Copied!";
        setTimeout(function () { copyBtn.textContent = "Copy"; }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(code).then(done, done);
      } else {
        done();
      }
    });

    document.getElementById("reset-form").addEventListener("click", function () {
      form.reset();
      updateCount();
      resultCard.classList.add("hidden");
      window.scrollTo({ top: 0, behavior: "smooth" });
      desc.focus();
    });
  }

  function escapeHtml(s) {
    const div = document.createElement("div");
    div.appendChild(document.createTextNode(String(s)));
    return div.innerHTML;
  }
})();
