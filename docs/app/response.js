// Response drill. Scripted text only: these are not sensor inputs or a classifier, and the incident level comes from the
// person alone. Nothing the instruments say can raise or lower it.
import { $, download } from "./page.js";

// radio, camera, sound, what they support together, how to record it
const REPORTS = {
  quiet: ["No report", "Object visible", "Wind noise",
    "One visual observation. No radio report does not establish autonomous flight, identity or intent.",
    "Record the visual observation separately. The radio report is absent."],
  conflict: ["Activity reported", "Object identified as a bird", "Inconclusive",
    "Conflicting evidence. The radio report could be unrelated to the object in the image.",
    "Keep the conflicting accounts. Do not merge unrelated observations into one event."],
  old: ["No report", "Frozen frame, 30 s old", "Unavailable",
    "Stale image. The last frame describes the past. Current conditions are unknown.",
    "Mark the image as historical. Record when the feed last updated."],
  out: ["Disconnected", "Unavailable", "Disconnected",
    "Coverage unavailable. No source is reporting. Do not issue an all-clear.",
    "Mark the interval as missing coverage. Recovery does not establish what happened during the gap."],
  double: ["Two reports", "One object visible", "One sound reported",
    "Count unknown. Multiple reports can describe the same object. The sound could have a different source.",
    "Flag possible duplicates. Leave the aircraft count unknown."],
  agree: ["Activity reported", "Aircraft visible", "Sound reported",
    "Reports are consistent with an aircraft. They do not establish a common source, the flight mode or a threat.",
    "Preserve each source separately. Agreement does not establish identity or intent."],
};
// title, advice, protect people, report safely
const INCIDENTS = {
  unknown: ["Unassessed", "No incident information is available. This does not mean the area is clear.",
    "Keep routine precautions in place. Missing reports are not evidence of safety.",
    "Do not describe an unverified signal as an aircraft. Record which sources were available."],
  concern: ["Safety review", "Follow the site reporting procedure. Record only direct observations when safe. Do not approach or pursue anyone.",
    "Avoid approaching the aircraft, its operator or any debris. Follow your site’s safety plan.",
    "If you witness dangerous operation, contact local first responders. Explain what you saw and when."],
  alert: ["Official warning", "Follow the issuing authority’s instructions immediately. Do not wait for a sensor reading.",
    "Follow official shelter or evacuation instructions. Do not delay to inspect the display.",
    "Use official updates. When safe, tell the designated safety contact which warning you received."],
  danger: ["Emergency", "Get to safety and contact local emergency services as soon as it is safe. Stay away from debris.",
    "Leave immediate danger if safe to do so. Keep away from fallen objects and warn others from safety.",
    "Contact local emergency services. Give your location, immediate hazards and known injuries. Follow dispatcher instructions."],
};

function update() {
  const [radio, camera, sound, finding, record] = REPORTS[$("exercise").value];
  const [title, advice, protect, notify] = INCIDENTS[$("incident").value];
  $("reports").replaceChildren(...Object.entries({ Radio: radio, Camera: camera, Sound: sound }).map(([name, text]) => {
    const div = document.createElement("div"), b = document.createElement("b");
    b.textContent = name;
    div.append(b, text);
    return div;
  }));
  for (const [id, text] of Object.entries({ finding, severity: title, response: advice, protect, notify, reviewNote: record })) $(id).textContent = text;
  $("practice").textContent = [
    "TRAINING ONLY, SYNTHETIC REPORT", `Human input: ${$("incident").selectedOptions[0].text}`, `Response: ${title}`,
    `Radio: ${radio}`, `Camera: ${camera}`, `Sound: ${sound}`, `Limit: ${finding}`, `Review: ${record}`, "Intent unknown. No report sent.",
  ].join("\n");
}
$("exercise").onchange = $("incident").onchange = update;
$("saveBrief").onclick = () => download("practice-only.txt", $("practice").textContent, "text/plain");
update();
