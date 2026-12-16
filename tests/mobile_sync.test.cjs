const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const code = fs.readFileSync(require.resolve("../mobile_server/static/app.js"), "utf8");

function phone() {
  const elements = {};
  const select = k => elements[k] ??= { value: "", style: {}, querySelectorAll: () => [] };
  const localStorage = {
    getItem(k) { return this[k] ?? null; },
    setItem(k,v) { this[k] = v; },
    removeItem(k) { delete this[k]; }
  };
  const ctx = { localStorage, document: {documentElement:{}, querySelector: select, querySelectorAll: () => []},
    navigator: {onLine:false}, window:{addEventListener(){}}, setInterval(){},
    crypto:{randomUUID:()=>"report-1"}, alert(msg){ctx.warning=msg;} };
  vm.runInNewContext(code + "\nglobalThis.store = S;", ctx);
  ctx.startSession({staff_id:"A",token:"a"});
  return {ctx, select, store:ctx.store};
}

test("only accepted reports leave the queue, refused reports require explicit retry", async () => {
  const {ctx,store} = phone();
  store.set("outbox", [{report_id:"a"}, {report_id:"b",request_id:"visit",notes:"retain"}]);
  let calls = 0;
  ctx.api = async () => { calls++; return {accepted:["a"], refused:["b"]}; };
  await ctx.flush();
  await ctx.flush();
  assert.equal(calls,1);
  assert.equal(store.get("outbox").length,1);
  assert.equal(store.get("outbox")[0].notes,"retain");
  ctx.api = async () => ({accepted:["b"]});
  await ctx.flush(true);
  assert.equal(store.get("outbox").length,0);
});

test("storage failure preserves draft and displays warning", () => {
  const {ctx,store,select} = phone();
  store.set("visits",[{request_id:"v"}]);
  ctx.renderVisit("v");
  select("#st_done").onclick();
  select("#rcpt").value="123";
  select("#view").oninput();
  ctx.localStorage.setItem = () => {throw Error("full");};
  select("#save").onclick();
  assert.equal(store.get("draft_v").receipt_number,"123");
  assert.match(ctx.warning,/not saved/);
});

test("expired session cannot transfer pending work to another clinician", () => {
  const {ctx,store} = phone();
  store.set("session",null);
  store.set("outbox",[{report_id:"pending"}]);
  assert.throws(()=>ctx.startSession({staff_id:"B"}), /previous clinician/);
  ctx.startSession({staff_id:"A",token:"new"});
  assert.equal(store.get("outbox")[0].report_id,"pending");
});
