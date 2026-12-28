// 程式碼上色的 rehype 外掛：只註冊 TA 會用到的語言。
// 不用 rehype-highlight：它固定 import lowlight 的 common 語言包（約 37 種），bundle 會多數百 KB。
import type { Element, ElementContent, Root } from "hast";
import { toText } from "hast-util-to-text";
import bash from "highlight.js/lib/languages/bash";
import json from "highlight.js/lib/languages/json";
import python from "highlight.js/lib/languages/python";
import yaml from "highlight.js/lib/languages/yaml";
import { createLowlight } from "lowlight";
import { visit } from "unist-util-visit";

const lowlight = createLowlight({ python, bash, json, yaml });
lowlight.registerAlias({
  python: ["py"],
  bash: ["sh", "shell", "console", "powershell", "ps1"],
  yaml: ["yml"],
});

function languageOf(node: Element): string | null {
  const cls: unknown = node.properties.className;
  const list = Array.isArray(cls) ? cls : typeof cls === "string" ? cls.split(" ") : [];
  for (const c of list) {
    const m = /^(?:lang|language)-(.+)$/.exec(String(c));
    if (m?.[1]) return m[1].toLowerCase();
  }
  return null;
}

export function rehypeHighlightLite() {
  return (tree: Root) => {
    visit(tree, "element", (node: Element, _i, parent) => {
      if (node.tagName !== "code" || !parent || (parent as Element).tagName !== "pre") return;
      const lang = languageOf(node);
      if (!lang || !lowlight.registered(lang)) return; // 沒標語言或不支援就保持原樣
      const result = lowlight.highlight(lang, toText(node, { whitespace: "pre" }));
      const cls = Array.isArray(node.properties.className) ? node.properties.className : [];
      node.properties.className = [...cls, "hljs"];
      node.children = result.children as ElementContent[];
    });
  };
}
