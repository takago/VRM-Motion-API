import { readFileSync, writeFileSync, readdirSync } from "node:fs";
const modules = [
  "three",
  ...readdirSync("node_modules/@pixiv").map((name) => "@pixiv/" + name),
];
const licenses = new Map();
for (const mod of modules) {
  const text = readFileSync("node_modules/" + mod + "/LICENSE", "utf8").trim();
  licenses.set(text, [...(licenses.get(text) || []), mod]);
}
writeFileSync(
  "../motion_api/ui/NOTICE.txt",
  Array.from(
    licenses,
    ([license, names]) => names.join(", ") + "\n\n" + license + "\n",
  ).join("\n"),
);
