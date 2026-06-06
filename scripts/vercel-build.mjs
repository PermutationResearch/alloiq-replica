import { access, readdir } from "node:fs/promises";

const required = [
  "public/index.html",
  "public/dashboard.html",
  "public/app.js",
  "public/styles.css",
  "public/data/brief.json",
  "public/data/latest.json",
];

for (const file of required) {
  await access(file);
}

const publicFiles = await readdir("public");
if (!publicFiles.length) {
  throw new Error("public/ is empty");
}

console.log("Static Vercel build ready: public/");
