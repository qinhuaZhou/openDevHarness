const assert = require("node:assert/strict");
const baseURL = "http://127.0.0.1:" + Number(process.argv[2]);
const rejected = "未注册，请检查验证状态或是否重复注册";
const cases = [
  ["60-123", false, false], ["60-123", true, true], ["60 123", true, false]
];

async function records(get) {
  const rows = await get("/records");
  for (const key of ["events", "accounts"]) assert.deepEqual(rows[key].sort(), ["10","60123"]);
}

async function scriptCheck() {
  // Exercise the trusted inline handler with a small DOM substitute, without browser claims.
  const html = await (await fetch(baseURL)).text();
  const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  assert.equal(scripts.length, 1);
  const button = {}, output = {}, phone = {}, verified = {};
  const form = {elements:{phone, verified}, querySelector: sel => sel === "button" ? button : null};
  const document = {querySelector: sel => ({form,output})[sel]};
  let fail = true;
  async function send(path, options) {
    assert.equal(path, "/register");
    assert.equal(button.disabled, true);
    assert.equal(options.method, "POST");
    assert.deepEqual(JSON.parse(options.body), {phone:phone.value, verified:verified.checked});
    if (fail) throw Error("simulated network failure");
    return fetch(baseURL + path, options);
  }
  require("node:vm").runInNewContext(scripts[0][1], {document, fetch:send}, {timeout:1000});
  for (const [number, value, success] of [["10", true, false], ...cases]) {
    phone.value = number;
    verified.checked = value;
    let prevented = false;
    await form.onsubmit({preventDefault(){prevented = true;}});
    assert.equal(prevented, true);
    assert.equal(button.disabled, false);
    assert.equal(output.textContent, fail ? "请求失败，请重试" : success ? "注册成功" : rejected);
    fail = false;
  }
  await records(async path => (await fetch(baseURL + path)).json());
  console.log("Node form script PASS (simulated DOM)");
}

async function browserCheck(chromium) {
  const browser = await chromium.launch({executablePath: process.env.ODH_BROWSER || undefined,
                                          timeout:12000, chromiumSandbox:true});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.setDefaultTimeout(5000);
    await page.goto(baseURL);
    const phone = page.getByRole("textbox");
    const button = page.getByRole("button");
    const verified = page.getByRole("checkbox");
    const status = page.getByRole("status");
    const contract = await (await fetch(baseURL + "/openapi.json")).json();
    const operation = contract.paths["/register"].post;
    const fields = operation.requestBody.content["application/json"].schema.properties;
    assert.equal((await page.getByRole("heading", {level:1}).textContent()).trim(), contract.info.title.trim());
    assert.equal((await button.textContent()).trim(), operation.summary.trim());
    assert.equal(await phone.getAttribute("name"), "phone");
    assert.equal(await phone.getAttribute("type"), "tel");
    assert.equal(await phone.getAttribute("maxlength"), "64");
    assert.equal(await verified.getAttribute("name"), "verified");
    for (const [locator, field] of [[phone, fields.phone], [verified, fields.verified]]) {
      assert.equal(await locator.evaluate(el => el.labels[0].textContent.trim()), field.title.trim());
    }
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await button.click();
    assert.equal(await phone.evaluate(el => el.validity.valueMissing), true);
    await phone.fill("10");
    await page.route("**/register", route => route.abort(), {times:1});
    await button.click();
    await status.filter({hasText:"请求失败"}).waitFor();
    for (const [number, value, expected] of cases) {
      await phone.fill(number);
      await verified.setChecked(value);
      const [response] = await Promise.all([
        page.waitForResponse(r => r.url() === baseURL + "/register"), button.click()
      ]);
      assert.equal(response.status(), 200);
      assert.deepEqual(response.request().postDataJSON(), {phone:number, verified:value});
      assert.equal(await response.json(), expected);
      await status.filter({hasText:expected ? "注册成功" : rejected}).waitFor();
      assert.equal(await button.isEnabled(), true);
    }
    await page.setViewportSize({width:1280,height:800});
    assert.ok(await button.isVisible());
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
}

async function check() {
  if (process.argv.includes("--script-only")) {
    const result = await fetch(baseURL + "/register", {method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({phone:"10",verified:true})});
    assert.equal(await result.json(), true);
    return scriptCheck();
  }
  const { chromium, request } = require("playwright");
  const api = await request.newContext({ baseURL, timeout: 5000 });
  try {
    for (const [phone, verified, code, expected] of [
      ["10", "false", 400, {error:"Invalid registration"}],
      ["10", false, 200, false], ["1-0", true, 200, true], ["1 0", true, 200, false]
    ]) {
      const response = await api.post("/register", {data:{phone, verified}});
      assert.equal(response.status(), code);
      assert.deepEqual(await response.json(), expected);
    }
    assert.deepEqual(await (await api.get("/records")).json(), {accounts:["10"], events:["10"]});
    console.log("Playwright HTTP PASS");
    if (process.argv.includes("--api-only")) return;
    await browserCheck(chromium);
    await records(async path => (await api.get(path)).json());
    console.log("Playwright UI PASS");
  } finally { await api.dispose(); }
}
async function artifactCheck() {
  const index = process.argv.indexOf("--artifact");
  if (index === -1) return;
  const [artifact, page, contract] = process.argv.slice(index + 1);
  const {createHash} = require("node:crypto");
  const get = async path => {
    const response = await fetch(baseURL + path, {redirect:"error", signal:AbortSignal.timeout(5000)});
    assert.equal(response.status, 200);
    return response;
  };
  assert.deepEqual(await (await get("/health")).json(), {ok:true, artifact});
  for (const [path, expected] of [["/",page], ["/openapi.json",contract]]) {
    const data = await (await get(path)).arrayBuffer();
    assert.equal(createHash("sha256").update(new Uint8Array(data)).digest("hex"), expected);
  }
  const pair = await Promise.all(["77-2","77 2"].map(async phone => {
    const response = await fetch(baseURL + "/register", {
      method:"POST", headers:{"Content-Type":"application/json"}, redirect:"error",
      signal:AbortSignal.timeout(5000), body:JSON.stringify({phone,verified:true})
    });
    assert.equal(response.status,200);
    return response.json();
  }));
  assert.deepEqual(pair.sort(),[false,true]);
  const rows = await (await get("/records")).json();
  for (const key of ["events","accounts"]) assert.deepEqual(rows[key].sort(),["10","60123","772"]);
  console.log("Artifact PASS " + artifact);
}
check().then(artifactCheck).catch(error => {console.error(error.message.split("\n")[0]); process.exitCode=1;});
