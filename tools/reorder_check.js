// Usage: node tools/reorder_check.js apps/web/src/lib/reorder.ts  (needs the typescript package installed globally or via npm root -g)
const ts = require(require("child_process").execSync("npm root -g").toString().trim() + "/typescript");
const src = require("fs").readFileSync(process.argv[2], "utf8");
const js = ts.transpileModule(src, { compilerOptions: { module: "commonjs", target: "es2019" } }).outputText;
const m = { exports: {} }; new Function("module", "exports", js)(m, m.exports);
const { moveSlot, initialOrder } = m.exports; const assert = require("assert");
assert.deepStrictEqual(moveSlot([0,1,2,3], 0, 2), [1,2,0,3]);
assert.deepStrictEqual(moveSlot([0,1,2,3], 3, 0), [3,0,1,2]);
const same = [0,1,2]; assert.strictEqual(moveSlot(same, 1, 1), same); assert.strictEqual(moveSlot(same, 1, 3), same); assert.strictEqual(moveSlot(same, 9, 0), same); assert.strictEqual(moveSlot(same, 1, -1), same);
assert.deepStrictEqual(initialOrder([0,1,2], (s) => [3,1,2][s]), [1,2,0]);
assert.deepStrictEqual(initialOrder([0,1,2], () => 0), [0,1,2]);
assert.deepStrictEqual(initialOrder([0,1,2], () => 5), [0,1,2]);
console.log("reorder ok");
