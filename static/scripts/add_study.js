const categories = JSON.parse($(".container").data("categories").replaceAll(/'/g, '"').replaceAll(/True/g, '"True"'));

$(document).ready(function() {
  // Handle clicking on the "Report Mistake" card
  $("#reportMistakeBtn").click(function() {
    $("#addStudyForm").hide();
    $("#reportMistakeForm").show();
    $('html, body').animate({
      scrollTop: $("#reportMistakeForm").offset().top - 20
    }, 500);
  });

  // Handle clicking on the "Add Study" card
  $("#addStudyBtn").click(function() {
    $("#reportMistakeForm").hide();
    $("#addStudyForm").show();
    $('html, body').animate({
      scrollTop: $("#addStudyForm").offset().top - 20
    }, 500);
  });

  // Handle cancel buttons
  $(".cancel-btn").click(function() {
    $(this).closest(".form-section").hide();
    $('html, body').animate({
      scrollTop: 0
    }, 500);
  });
});
// --- Fill in from PDF: /api/prefill suggests field values, the user checks them -------------

const META_FIELDS = ["title", "authors", "venue", "link", "abstract", "keywords", "Year"];

function formInputs(name) {
  // names are data.csv columns with spaces and brackets: compare instead of building a selector
  return $("#studyForm [name]").filter((_, el) => el.name === name);
}

function mark($inputs, evidence, flag) {
  const $box = $inputs.first().closest(".mb-3");
  $box.addClass("prefilled").toggleClass("prefill-flagged", Boolean(flag));
  const hint = [evidence && `From the paper: "${evidence}"`, flag && `Please check: ${flag}`].filter(Boolean).join("\n");
  $box.attr("title", hint || "Suggested from the PDF");
}

function fillField(name, value) {
  // returns parts of the value the form cannot hold (e.g. the N of "Yes (N=18)")
  const $inputs = formInputs(name);
  if (!$inputs.length || !value) return [];
  if ($inputs.first().attr("type") !== "checkbox") {
    $inputs.first().val(value);
    return [];
  }
  const leftover = [];
  for (const part of value.split(", ").map((v) => v.trim()).filter(Boolean)) {
    const base = part.replace(/\s*\(.*\)$/, "");
    let $box = $inputs.filter((_, el) => el.value === part);
    if (!$box.length) $box = $inputs.filter((_, el) => el.value === base);
    if ($box.length) {
      $box.prop("checked", true);
      if (base !== part && $box.val() === base) leftover.push(part);
    } else {
      const $other = formInputs(`${name}_other`);
      if ($other.length) $other.val([$other.val(), part].filter(Boolean).join(", "));
      else leftover.push(part);
    }
  }
  return leftover;
}

async function prefillFromPdf() {
  const file = $("#prefillPdf")[0].files[0];
  const $status = $("#prefillStatus");
  const $notes = $("#prefillNotes").empty();
  if (!file) {
    $status.text("Please choose a PDF first.");
    return;
  }
  const body = new FormData();
  body.append("pdf", file);
  body.append("doi", $("#prefillDoi").val());
  $("#prefillBtn").prop("disabled", true);
  $status.text("Analysing the paper, this takes about a minute ...");
  try {
    const response = await fetch("/api/prefill", {
      method: "POST",
      headers: { "X-CSRFToken": $("#studyForm input[name=csrf_token]").val() },
      body,
    });
    const data = response.status === 429
      ? { ok: false, message: "You have reached the daily limit for PDF analyses. Please fill in the form by hand." }
      : await response.json();
    if (!data.ok) {
      $status.text(data.message || "The PDF could not be analysed.");
      return;
    }
    for (const key of META_FIELDS) {
      const $input = formInputs(key);
      if (data.meta[key] && !$input.val()) {
        $input.val(data.meta[key]);
        mark($input, "", "");
      }
    }
    const details = [];
    let flagged = 0;
    for (const [name, field] of Object.entries(data.fields)) {
      const $inputs = formInputs(name);
      if (!$inputs.length) continue;
      const leftover = fillField(name, field.value);
      if (leftover.length) details.push(`${name.split("_PANEL_").pop()}: ${leftover.join(", ")}`);
      mark($inputs, field.evidence, field.flag);
      if (field.flag) flagged += 1;
    }
    if (details.length) {
      const $info = $("#additionalInfo");
      $info.val([$info.val(), "Suggested from the PDF:", ...details].filter(Boolean).join("\n"));
    }
    $("#studyForm input[name=prefilledFromPdf]").remove();
    const fields = flagged === 1 ? "1 field" : `${flagged} fields`;
    $("<input>", { type: "hidden", name: "prefilledFromPdf", value: `yes, ${fields} flagged for checking` })
      .appendTo("#studyForm");
    $status.text(`Done: the fields below are filled in, ${fields} marked "please check". Hover over a field to see why.`);
    for (const note of data.notes) $("<li>").text(note).appendTo($notes);
  } catch (error) {
    console.error("Prefill failed:", error);
    $status.text("The PDF could not be analysed. Please fill in the form by hand.");
  } finally {
    $("#prefillBtn").prop("disabled", false);
  }
}

$(document).ready(() => $("#prefillBtn").on("click", prefillFromPdf));
