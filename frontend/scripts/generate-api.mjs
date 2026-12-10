import { readFile, writeFile, mkdir } from "node:fs/promises";

// Deliberately small generator for the versioned sprint-1 JSON Schema subset.
// Unsupported schemas fail loudly rather than silently producing loose types.
const schema = JSON.parse(
  await readFile(
    new URL("../../contracts/openapi.json", import.meta.url),
    "utf8",
  ),
);
function typeOf(value) {
  if (value.$ref) return value.$ref.split("/").at(-1);
  if ("const" in value) return JSON.stringify(value.const);
  if (value.enum)
    return value.enum.map((item) => JSON.stringify(item)).join(" | ");
  if (value.anyOf || value.oneOf)
    return `(${(value.anyOf ?? value.oneOf).map(typeOf).join(" | ")})`;
  if (value.allOf) return `(${value.allOf.map(typeOf).join(" & ")})`;
  if (value.type === "array") return `Array<${typeOf(value.items)}>`;
  if (value.type === "object" && !value.properties)
    return `Record<string, ${value.additionalProperties && value.additionalProperties !== true ? typeOf(value.additionalProperties) : "unknown"}>`;
  if (value.type === "object")
    return `{ ${Object.entries(value.properties ?? {})
      .map(
        ([key, item]) =>
          `${JSON.stringify(key)}${value.required?.includes(key) ? "" : "?"}: ${typeOf(item)}`,
      )
      .join(
        "; ",
      )}${value.additionalProperties ? `${Object.keys(value.properties ?? {}).length ? "; " : ""}[key: string]: ${value.additionalProperties === true ? "unknown" : typeOf(value.additionalProperties)}` : ""} }`;
  if (value.type === "integer" || value.type === "number") return "number";
  if (["string", "boolean", "null"].includes(value.type)) return value.type;
  if (
    Object.keys(value).every((key) =>
      ["title", "description", "default", "examples"].includes(key),
    )
  )
    return "unknown";
  throw new Error(
    "Unsupported schema; extend the generator before changing the API",
  );
}
const generated =
  "// Generated from contracts/openapi.json. Run npm run api:generate.\n" +
  Object.entries(schema.components.schemas)
    .map(
      ([name, value]) =>
        `export type ${name} = ${typeOf(value)}\n` +
        (value.enum
          ? `export const ${name.toUpperCase()}_VALUES = ${JSON.stringify(value.enum)} as const\n`
          : ""),
    )
    .join("\n");
const target = new URL("../src/generated/api.ts", import.meta.url);
if (process.argv.includes("--check")) {
  if ((await readFile(target, "utf8")) !== generated)
    throw new Error("Generated API types are stale; run npm run api:generate");
} else {
  await mkdir(new URL("../src/generated/", import.meta.url), {
    recursive: true,
  });
  await writeFile(target, generated);
}
