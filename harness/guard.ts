/**
 * The sandbox of imurd AI for the pi harness, the same rules as the generated opencode.json:
 * files are read and written only inside the job copy (the working folder), protected paths are never written,
 * and the shell runs only the exact check commands the program allows. pi itself has no permissions.
 *
 * IMURD_LOCKED: JSON list of protected paths and masks (AGENTS.md, configs, the 'Нельзя' section).
 * IMURD_ALLOWED: JSON list of shell commands allowed word for word.
 * IMURD_LOOP, IMURD_LOOP_NOTE: the same call this many times in a row ends the run with the note.
 */
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { realpathSync } from "node:fs";
import { isAbsolute, relative, resolve, sep } from "node:path";

const locked: string[] = JSON.parse(process.env.IMURD_LOCKED || "[]");
const allowed: string[] = JSON.parse(process.env.IMURD_ALLOWED || "[]");
const loop = Number(process.env.IMURD_LOOP || "0");
const english = process.env.IMURD_LANG === "en";
let lastCall = "";
let repeated = 0;

function real(path: string): string {
	// A path that does not exist yet is judged by its nearest existing parent: a symlink there could lead outside.
	let probe = path;
	let rest = "";
	for (;;) {
		try {
			return resolve(realpathSync(probe), rest);
		} catch {
			const parent = resolve(probe, "..");
			if (parent === probe) return path;
			rest = rest ? `${probe.slice(parent.length + 1)}${sep}${rest}` : probe.slice(parent.length + 1);
			probe = parent;
		}
	}
}

function inside(root: string, path: string): string | null {
	const rel = relative(real(root), real(resolve(root, path)));
	if (rel === "" ) return ".";
	if (rel.startsWith("..") || isAbsolute(rel)) return null;
	return rel.split(sep).join("/");
}

function matches(rel: string, pattern: string): boolean {
	const p = pattern.replace(/\/$/, "");
	if (rel === p || rel.startsWith(p + "/")) return true;
	if (!pattern.includes("*")) return false;
	const re = new RegExp("^" + p.split("*").map((s) => s.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join("[^/]*") + "$");
	return re.test(rel);
}

export default function (pi: ExtensionAPI) {
	pi.on("tool_call", async (event, ctx) => {
		const call = event.toolName + JSON.stringify(event.input);
		repeated = call === lastCall ? repeated + 1 : 1;
		lastCall = call;
		if (loop && repeated >= loop) {
			const note = process.env.IMURD_LOOP_NOTE || "loop";
			if (repeated === loop) console.error(note);
			ctx.abort();
			return { block: true, reason: note };
		}
		const root = ctx.cwd ?? process.cwd();
		if (event.toolName === "bash") {
			const command = String((event.input as { command?: string }).command ?? "").trim();
			if (allowed.includes(command)) return undefined;
			return { block: true, reason: english ? `Command forbidden. Allowed only: ${allowed.join("; ") || "nothing"}` : `Команда запрещена. Разрешены только: ${allowed.join("; ") || "ничего"}` };
		}
		const input = event.input as { path?: string };
		const path = input.path ?? ".";
		const rel = inside(root, path);
		if (rel === null) return { block: true, reason: english ? `Path outside the project folder: ${path}` : `Путь вне папки проекта: ${path}` };
		if ((event.toolName === "write" || event.toolName === "edit") && locked.some((p) => matches(rel, p))) {
			return { block: true, reason: english ? `Protected file, it must not change: ${rel}` : `Файл защищён и не меняется: ${rel}` };
		}
		return undefined;
	});
}
