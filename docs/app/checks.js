// Receiver checks: runs the virtual receiver's fault cases and shows the states it went through.
import { $, download, say } from "./page.js";
import { runAcceptance } from "./virtual-receiver.js";

const NORMAL = { Ready: "ready", Consistent: "ready", Starting: "", Checking: "" };
const cell = (...children) => { const td = document.createElement("td"); td.append(...children); return td; };
function states(values) {
  const list = document.createElement("div");
  list.className = "states";
  for (const v of values) list.append(Object.assign(document.createElement("span"), { textContent: v, className: NORMAL[v] ?? "fault" }));
  return list;
}

let report;
async function run() {
  $("runChecks").disabled = $("saveChecks").disabled = true;
  $("checkRows").replaceChildren();
  say("soak", "");
  try {
    const start = performance.now();
    report = await runAcceptance(async (n, total) => {
      say("benchStatus", `Checking ${Math.round(n / total * 100)}%`);
      await new Promise(done => setTimeout(done, 0));
    });
    report.elapsedMs = Math.round(performance.now() - start);
    const { blocks, simulatedSeconds, retained } = report.soak;
    for (const c of report.cases) {
      const row = document.createElement("tr");
      row.dataset.id = c.id;
      if (!c.passed) row.className = "failed";
      const seen = c.id === "soak"
        ? c.passed ? `${blocks.toLocaleString()} blocks accepted in order, with ${retained} timestamps kept` : `Expected ${c.expected.join(", ")}. Got ${c.observed.join(", ")}.`
        : states(c.observed);
      row.append(cell(c.name), cell(seen, ...(c.passed || c.id === "soak" ? [] : ["Expected", states(c.expected)])), cell(c.passed ? "Pass" : "Fail"));
      $("checkRows").append(row);
    }
    say("benchStatus", `${report.cases.filter(c => c.passed).length} of ${report.cases.length} passed`);
    $("benchStatus").className = report.passed ? "clear" : "alert";
    say("soak", `The longest check covers ${simulatedSeconds / 3600} simulated hours. All of them took ${report.elapsedMs} ms here.`);
    $("saveChecks").disabled = false;
  } catch {
    say("benchStatus", "Checks did not finish");
    say("soak", "Reload the page and run them again.");
  } finally { $("runChecks").disabled = false; }
}
$("runChecks").onclick = run;
$("saveChecks").onclick = () => download("virtual-receiver.json", JSON.stringify(report, null, 2), "application/json");
run();
