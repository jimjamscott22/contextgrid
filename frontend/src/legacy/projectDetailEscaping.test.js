// Runs the legacy Jinja page's own scripts (web/templates/project_detail.html)
// to check that stored text cannot break out of an HTML attribute.
// Plain JS: reading the file needs Node APIs, which src/ is type-checked without.
import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, expect, it, vi } from "vitest";

const TEMPLATE = readFileSync(
  path.resolve(import.meta.dirname, "../../../web/templates/project_detail.html"),
  "utf8",
);

const PAYLOAD = `a" onmouseover="alert(1)" x='y' &quot;<img src=x onerror=alert(1)>`;

/** Load the page's static markup, then run the one script under `heading`. */
function runSection(heading, body) {
  // DOMParser never runs scripts, so the page's code only runs where we call it below.
  const page = new DOMParser().parseFromString(TEMPLATE, "text/html");
  const scripts = [...page.querySelectorAll("script")];
  scripts.forEach((element) => element.remove());
  document.body.replaceChildren(...page.body.childNodes);
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => body })));

  const script = scripts
    .map((element) => element.textContent)
    .find((source) => source.includes(`// ${heading}\n`));
  if (!script) throw new Error(`No "${heading}" script in the template`);
  const source = script
    .replaceAll("{{ project.id }}", "1")
    .replaceAll("{{ api_base_url }}", "http://api.test");
  new Function(source)();
}

function expectNoInjection(container) {
  const elements = [...document.querySelectorAll(`${container} *`)];
  const handlers = elements.flatMap((el) =>
    el.getAttributeNames().filter((name) => name.startsWith("on")),
  );
  expect(handlers).toEqual([]);
  expect(document.querySelector(`${container} img`)).toBeNull();
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

it("keeps a hostile link URL inside href", async () => {
  const url = `https://example.com/${PAYLOAD}`;
  runSection("Resource Links Management", {
    links: [{ id: 1, title: PAYLOAD, url, link_type: "other" }],
  });

  const link = await vi.waitUntil(() => document.querySelector("#links-list a"));
  expectNoInjection("#links-list");
  expect(link.getAttribute("href")).toBe(url);
  expect(link.textContent).toBe(PAYLOAD);
});

it("keeps a hostile command inside data-command, unchanged for copying", async () => {
  runSection("Commands Management", {
    commands: [{ id: 1, label: PAYLOAD, command: PAYLOAD }],
  });

  const button = await vi.waitUntil(() =>
    document.querySelector("#commands-list .command-copy-btn"),
  );
  expectNoInjection("#commands-list");
  expect(button.dataset.command).toBe(PAYLOAD);
});

it("keeps a hostile tag inside data-tag", async () => {
  runSection("Tag Management", [PAYLOAD]);
  // Removing a server-rendered tag makes the page re-render the rest from the API.
  document.querySelector("#tags-list .tag-remove-btn").click();

  const link = await vi.waitUntil(() =>
    [...document.querySelectorAll("#tags-list a")].find((el) => el.textContent === PAYLOAD),
  );
  expectNoInjection("#tags-list");
  const button = link.parentElement.querySelector(".tag-remove-btn");
  expect(button.dataset.tag).toBe(PAYLOAD);
});
