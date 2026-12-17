import { createHash, randomUUID } from "node:crypto";
import { mkdir, open, readFile, rename, rm } from "node:fs/promises";
import { dirname } from "node:path";
var sha256 = (value) => createHash("sha256").update(value).digest("hex");
var serialize = (value) => JSON.stringify(value, null, 2) + `
`;
var readJson2 = async (path) => JSON.parse(await readFile(path, "utf8"));
var missing = (error) => error.code === "ENOENT";
async function atomicWrite(path, content) {
  await mkdir(dirname(path), { recursive: true });
  const temporary = `${path}.${randomUUID()}.tmp`;
  try {
    const file = await open(temporary, "wx", 384);
    try {
      await file.writeFile(content);
      await file.sync();
    } finally {
      await file.close();
    }
    await rename(temporary, path);
  } finally {
    await rm(temporary, { force: true });
  }
}

export {sha256,missing,atomicWrite};
