// 由後端 OpenAPI 產生 TS 型別：src/api/schema.d.ts（請求內容用這裡的型別，前後端不會不同步）。
// 用法：npm run gen:api（需要先建立後端 .venv）
import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import openapiTS, { astToString } from "openapi-typescript";

const here = dirname(fileURLToPath(import.meta.url));
const backend = join(here, "..", "..", "backend");
const python = join(backend, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const dump = [
  "import json, sys",
  "from ai_ta.api.app import create_app",
  "from ai_ta.bootstrap import Container",
  "from ai_ta.config import load_settings",
  "sys.stdout.reconfigure(encoding='utf-8')",
  "print(json.dumps(create_app(container=Container(load_settings('test'))).openapi(), ensure_ascii=False))",
].join("\n");
const spec = JSON.parse(execFileSync(python, ["-c", dump], { cwd: backend, encoding: "utf-8", stdio: ["ignore", "pipe", "ignore"] }));
const ast = await openapiTS(spec, { defaultNonNullable: false });
const out = join(here, "..", "src", "api", "schema.d.ts");
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, "// 由 scripts/gen-api.mjs 產生，請勿手動修改。\n" + astToString(ast));
console.log(`已寫入 ${out}`);
