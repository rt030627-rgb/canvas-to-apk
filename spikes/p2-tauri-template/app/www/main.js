import { add } from "/module.js";

const EXPECTED_DOWNLOAD_NAME = "p2-spike-download.bin";
const EXPECTED_BYTES = [0, 255, 1, 2, 65, 10, 13, 128];
const statusNode = document.querySelector("#status");
const resultsNode = document.querySelector("#results");
const testName = new URLSearchParams(location.search).get("spikeTest");
const assertions = {};
const errors = [];

window.addEventListener("error", (event) => errors.push(`error: ${event.message}`));
window.addEventListener("unhandledrejection", (event) => errors.push(`unhandledrejection: ${String(event.reason)}`));

function check(name, condition, detail = "") {
  assertions[name] = { pass: Boolean(condition), detail: String(detail) };
}

async function postReport(extra = {}) {
  const report = {
    stage: testName,
    origin: location.origin,
    protocol: location.protocol,
    assertions,
    errors,
    ...extra,
  };
  resultsNode.textContent = JSON.stringify(report, null, 2);
  statusNode.textContent = `Completed ${testName}: ${Object.values(assertions).every((item) => item.pass) ? "PASS" : "FAIL"}`;
  try {
    const response = await fetch("/__c2a_spike/report", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(report),
    });
    check("report_endpoint", response.ok, `HTTP ${response.status}`);
  } catch (error) {
    errors.push(`report endpoint: ${String(error)}`);
  }
  resultsNode.textContent = JSON.stringify({ ...report, assertions, errors }, null, 2);
}

async function gateOne() {
  const dataResponse = await fetch("/probe.json");
  const payload = await dataResponse.json();
  const wasmResponse = await fetch("/wasm_probe.wasm");
  const wasm = await WebAssembly.instantiateStreaming(wasmResponse);
  const icon = document.querySelector("img");
  if (!icon.complete) {
    await new Promise((resolve) => {
      icon.addEventListener("load", resolve, { once: true });
      icon.addEventListener("error", resolve, { once: true });
    });
  }
  check("esm_module", add(20, 22) === 42, `module add(20, 22)=${add(20, 22)}`);
  check("fetch", payload.message === "custom protocol fetch ok", JSON.stringify(payload));
  check("wasm_load_execute", wasm.instance.exports.add(19, 23) === 42, `wasm add(19, 23)=${wasm.instance.exports.add(19, 23)}`);
  check("sidecar_icon", icon.complete && icon.naturalWidth > 0, `naturalWidth=${icon.naturalWidth}`);
  check("not_file_protocol", location.protocol !== "file:", location.protocol);
  await postReport();
}

async function gateTwoWrite() {
  localStorage.setItem("c2a-p2-persist", "survives-full-process-exit-v1");
  check("localstorage_write", localStorage.getItem("c2a-p2-persist") === "survives-full-process-exit-v1");
  await postReport();
}

async function gateTwoRead() {
  const value = localStorage.getItem("c2a-p2-persist");
  check("localstorage_persisted_after_relaunch", value === "survives-full-process-exit-v1", `value=${String(value)}`);
  await postReport();
}

async function gateThreeASeed() {
  localStorage.setItem("c2a-p2-isolation", "value-from-app-A");
  check("app_a_write", localStorage.getItem("c2a-p2-isolation") === "value-from-app-A");
  await postReport();
}

async function gateThreeBProbe() {
  const before = localStorage.getItem("c2a-p2-isolation");
  const isolated = before !== "value-from-app-A";
  localStorage.setItem("c2a-p2-isolation", "value-from-app-B");
  check("app_b_cannot_read_a", isolated, `B initial value=${String(before)}`);
  check("app_b_write", localStorage.getItem("c2a-p2-isolation") === "value-from-app-B");
  await postReport();
}

async function gateThreeAVerify() {
  const value = localStorage.getItem("c2a-p2-isolation");
  check("app_a_preserved_after_b_write", value === "value-from-app-A", `A value=${String(value)}`);
  await postReport();
}

async function gateThreeBVerify() {
  const value = localStorage.getItem("c2a-p2-isolation");
  check("app_b_preserved_after_relaunch", value === "value-from-app-B", `B value=${String(value)}`);
  await postReport();
}

async function gateFourDownload() {
  const blob = new Blob([new Uint8Array(EXPECTED_BYTES)], { type: "application/octet-stream" });
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = EXPECTED_DOWNLOAD_NAME;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  check("blob_url_created", objectUrl.startsWith("blob:"), objectUrl);
  check("download_attribute_requested", anchor.download === EXPECTED_DOWNLOAD_NAME, anchor.download);
  setTimeout(async () => {
    URL.revokeObjectURL(objectUrl);
    await postReport({ downloadName: EXPECTED_DOWNLOAD_NAME, downloadBytes: EXPECTED_BYTES });
  }, 1000);
}

async function run() {
  if (!testName) {
    statusNode.textContent = `Running from ${location.href}`;
    return;
  }
  try {
    if (testName === "gate1") return await gateOne();
    if (testName === "gate2-write") return await gateTwoWrite();
    if (testName === "gate2-read") return await gateTwoRead();
    if (testName === "gate3-a-seed") return await gateThreeASeed();
    if (testName === "gate3-b-probe") return await gateThreeBProbe();
    if (testName === "gate3-a-verify") return await gateThreeAVerify();
    if (testName === "gate3-b-verify") return await gateThreeBVerify();
    if (testName === "gate4") return await gateFourDownload();
    check("known_test_stage", false, testName);
    await postReport();
  } catch (error) {
    errors.push(String(error));
    check("stage_completed_without_exception", false, String(error));
    await postReport();
  }
}

void run();
