// Run from the repository root. Standard output is a machine-readable report.
import { runAcceptance } from "../docs/app/virtual-receiver.js";
const start = performance.now();
const memory = [];
const report = await runAcceptance(n => memory.push({block:n, ...process.memoryUsage()}));
report.elapsedMs = performance.now()-start;
report.memorySamples = memory;
report.runtime = process.version;
report.processMemoryBytes = process.memoryUsage();
console.log(JSON.stringify(report, null, 2));
if (!report.passed) process.exitCode = 1;
