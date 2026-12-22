// Shared by the browser scripts: Chrome through playwright-core, found in the folder given on the command line.
import { createRequire } from "node:module";
import { resolve } from "node:path";

export async function launch(folder = ".") {
  const require = createRequire(resolve(folder, "package.json"));
  let playwright;
  try { playwright = require("playwright-core"); } catch { playwright = require("playwright"); }
  return playwright.chromium.launch({ channel: "chrome", headless: true });
}
