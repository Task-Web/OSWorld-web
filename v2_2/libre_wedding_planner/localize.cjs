// The pinned Planner release hardcodes these formats in its numeric formatter
// and chart labels. Leave locale tables, user input and stored amounts intact.
const fs = require("node:fs");
const path = require("node:path");
const chunks = "/app/.next/static/chunks";
const replacements = [
  ['`${e}€`', '`HK$${e}`'],
  ['`${e.toFixed(2)}€`', '`HK$${e.toFixed(2)}`'],
  ['callback:e=>e+"€"', 'callback:e=>"HK$"+e'],
  ['`${e.amount||0}€ - ', '`HK$${e.amount||0} - '],
];
function localize(source) {
  for (const [before, after] of replacements) source = source.split(before).join(after);
  return source;
}
for (const [file, expected] of [
  ["37nshfithkk0i.js", replacements.slice(0, 2)],
  ["3i_rehhazegw6.js", replacements.slice(2)],
]) {
  const asset = path.join(chunks, file);
  const source = fs.readFileSync(asset, "utf8");
  if (!expected.every(([pattern]) => source.includes(pattern))) throw Error("Unknown Planner formatter: " + file);
  fs.writeFileSync(asset, localize(source));
}
for (const entry of fs.readdirSync("/app/.next/server/chunks", {recursive: true})) {
  if (!entry.endsWith(".js")) continue;
  const asset = path.join("/app/.next/server/chunks", entry);
  const source = fs.readFileSync(asset, "utf8");
  const updated = localize(source);
  if (updated !== source) fs.writeFileSync(asset, updated);
}
const sheet = fs.readdirSync(chunks).find(file =>
  file.endsWith(".css") && fs.readFileSync(path.join(chunks, file), "utf8").includes(".flex{display:flex}")
);
if (!sheet) throw Error("Planner layout stylesheet missing");
fs.appendFileSync(path.join(chunks, sheet), fs.readFileSync(path.join(__dirname, "settings.css")));
