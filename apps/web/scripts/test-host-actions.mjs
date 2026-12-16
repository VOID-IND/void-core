import assert from "node:assert/strict";
import ts from "typescript";
import {readFileSync} from "node:fs";
const load = (file) => ts.transpileModule(readFileSync(new URL("../src/components/extensions/"+file+".ts", import.meta.url),"utf8"),
  {compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText;
const source = load("app-bridge")+"\n"+load("host-actions").replace(/import .* from ".\/app-bridge";/,"");
const {exportFile,destination,frameCsp} = await import("data:text/javascript;base64,"+Buffer.from(source).toString("base64"));
const bytes = new ArrayBuffer(5);
for (const path of ["../evil.png","bad.html","nul.pdf","x.exe.png","a\u202egnp.txt","a.png\n"]) assert.throws(()=>exportFile(path,bytes));
assert.throws(()=>exportFile("a.png",new ArrayBuffer(8388609)));
assert.equal(exportFile("diagram.svg",bytes).name,"diagram.svg.txt");
assert.equal(exportFile("a.png",bytes).blob.size,5);
assert.equal(destination({kind:"record",installation:"i",module:"main",parent:"r",id:"c"}),"/dashboard/apps/i/main?record=r&element=c");
assert.match(destination({kind:"https://evil.example",id:"a&b"}),/^\/dashboard\/lattice\?focus=a%26b$/);
assert.match(frameCsp("test"),/connect-src 'none'/);
console.log("Host export, navigation and CSP checks passed.");
