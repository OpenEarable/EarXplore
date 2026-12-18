// Shows one of the two forms and scrolls to it; Cancel hides it again
const reportForm = document.getElementById("reportMistakeForm");
const addForm = document.getElementById("addStudyForm");

// Scrolls smoothly to just above the element, or to the top of the page
function scrollToElement(element) {
  const top = element ? element.getBoundingClientRect().top + window.scrollY - 20 : 0;
  window.scrollTo({ top, behavior: "smooth" });
}

function showForm(form, other) {
  other.style.display = "none";
  form.style.display = "block";
  scrollToElement(form);
}

document.getElementById("reportMistakeBtn").addEventListener("click", () => showForm(reportForm, addForm));
document.getElementById("addStudyBtn").addEventListener("click", () => showForm(addForm, reportForm));

document.querySelectorAll(".cancel-btn").forEach((button) => {
  button.addEventListener("click", () => {
    button.closest(".form-section").style.display = "none";
    scrollToElement(null);
  });
});

// --- Fill in from PDF: /api/prefill suggests field values, the user checks them -------------

const studyForm = document.getElementById("studyForm");
const META_FIELDS = ["title", "authors", "venue", "link", "abstract", "keywords", "Year"];

// names are data.csv columns with spaces and brackets: compare instead of building a selector
const formInputs = (name) => [...studyForm.querySelectorAll("[name]")].filter((el) => el.name === name);

function mark(inputs, evidence, flag) {
  const box = inputs[0].closest(".mb-3");
  box.classList.add("prefilled");
  box.classList.toggle("prefill-flagged", Boolean(flag));
  const hint = [evidence && `From the paper: "${evidence}"`, flag && `Please check: ${flag}`].filter(Boolean).join("\n");
  box.title = hint || "Suggested from the PDF";
}

// Returns the parts of the value the form cannot hold (e.g. the N of "Yes (N=18)")
function fillField(inputs, name, value) {
  if (inputs[0].type !== "checkbox") {
    inputs[0].value = value;
    return [];
  }
  const leftover = [];
  for (const part of value.split(", ").map((v) => v.trim()).filter(Boolean)) {
    const base = part.replace(/\s*\(.*\)$/, "");
    const box = inputs.find((el) => el.value === part) || inputs.find((el) => el.value === base);
    if (box) {
      box.checked = true;
      if (box.value !== part) leftover.push(part);
    } else {
      const [other] = formInputs(`${name}_other`);
      if (other) other.value = [other.value, part].filter(Boolean).join(", ");
      else leftover.push(part);
    }
  }
  return leftover;
}

const PREFILL_MAX_BYTES = 20 * 1024 * 1024;  // as in app.py

async function prefillFromPdf() {
  const button = document.getElementById("prefillBtn");
  const status = document.getElementById("prefillStatus");
  const notes = document.getElementById("prefillNotes");
  const file = document.getElementById("prefillPdf").files[0];
  notes.replaceChildren();
  if (!file) {
    status.textContent = "Please choose a PDF first.";
    return;
  }
  if (file.size > PREFILL_MAX_BYTES) {
    status.textContent = "The PDF is larger than 20 MB. Please fill in the form by hand.";
    return;
  }
  const body = new FormData();
  body.append("pdf", file);
  button.disabled = true;
  status.textContent = "Analysing the paper, this takes about a minute ...";
  try {
    const response = await fetch("/api/prefill", {
      method: "POST",
      headers: { "X-CSRFToken": studyForm.querySelector("input[name=csrf_token]").value },
      body,
    });
    // errors of the web server in front of the app (e.g. its upload limit) come as HTML, not JSON
    const data = response.status === 429
      ? { ok: false, message: "You have reached the daily limit for PDF analyses. Please fill in the form by hand." }
      : response.status === 413
        ? { ok: false, message: "The PDF is too large for the server. Please fill in the form by hand." }
        : await response.json().catch(() => ({ ok: false, message: `The PDF could not be analysed (server error ${response.status}).` }));
    if (!data.ok) {
      status.textContent = data.message || "The PDF could not be analysed.";
      return;
    }
    for (const key of META_FIELDS) {
      const inputs = formInputs(key);
      if (data.meta[key] && inputs.length && !inputs[0].value) {
        inputs[0].value = data.meta[key];
        mark(inputs, "", "");
      }
    }
    const details = [];
    let flagged = 0;
    for (const [name, field] of Object.entries(data.fields)) {
      const inputs = formInputs(name);
      if (!inputs.length || !field.value) continue;
      const leftover = fillField(inputs, name, field.value);
      if (leftover.length) details.push(`${name.split("_PANEL_").pop()}: ${leftover.join(", ")}`);
      mark(inputs, field.evidence, field.flag);
      if (field.flag) flagged += 1;
    }
    if (details.length) {
      const info = document.getElementById("additionalInfo");
      info.value = [info.value, "Suggested from the PDF:", ...details].filter(Boolean).join("\n");
    }
    const fields = flagged === 1 ? "1 field" : `${flagged} fields`;
    let marker = studyForm.querySelector("input[name=prefilledFromPdf]");
    if (!marker) {
      marker = Object.assign(document.createElement("input"), { type: "hidden", name: "prefilledFromPdf" });
      studyForm.append(marker);
    }
    marker.value = `yes, ${fields} flagged for checking`;
    status.textContent = `Done: the fields below are filled in, ${fields} marked "please check". Hover over a field to see why.`;
    for (const note of data.notes) notes.append(Object.assign(document.createElement("li"), { textContent: note }));
  } catch (error) {
    console.error("Prefill failed:", error);
    status.textContent = "The PDF could not be analysed. Please fill in the form by hand.";
  } finally {
    button.disabled = false;
  }
}

document.getElementById("prefillBtn").addEventListener("click", prefillFromPdf);
