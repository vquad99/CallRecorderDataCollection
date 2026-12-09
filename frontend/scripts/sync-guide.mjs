// Copies the user guide, docs/USER_GUIDE.md, to public/guide/user-guide.md byte for byte (D-197).
// The in-app Guide page reads that copy at run time: the frontend's Docker build sees only
// frontend/, and the text is too big for a page's own code. A test fails when the two differ, so
// a change to the guide reaches the app with `npm run guide:sync`.
import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const source = resolve(frontend, "../docs/USER_GUIDE.md");
const target = resolve(frontend, "public/guide/user-guide.md");

mkdirSync(dirname(target), { recursive: true });
copyFileSync(source, target);
console.log("copied docs/USER_GUIDE.md to frontend/public/guide/user-guide.md");
