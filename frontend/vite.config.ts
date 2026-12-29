import { createReadStream, readFileSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { defineConfig, loadEnv, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import postcss, { type AtRule } from "postcss";

/** Keep the bundled viewer stylesheet inside the reader after lazy loading. */
function scopePdfViewerStyles(): Plugin {
  return {
    name: "paperloom-pdf-viewer-styles",
    enforce: "pre",
    transform(code, id) {
      const path = id.split("?")[0].replace(/\\/g, "/");
      if (!/\/pdfjs-dist\/(?:legacy\/)?web\/pdf_viewer\.css$/.test(path)) return;
      const sheet = postcss.parse(code, { from: path });
      sheet.walkRules((rule) => {
        // Nested selectors inherit the scoped outer rule. Animation steps
        // must retain their original from/to/percentage selectors.
        for (let parent = rule.parent; parent; parent = parent.parent) {
          if (parent.type === "rule" ||
              (parent.type === "atrule" && /keyframes$/i.test((parent as AtRule).name))) return;
        }
        rule.selectors = rule.selectors.map((selector) =>
          /^:root(?=$|[\s.:#\[>+~])/.test(selector)
            ? selector.replace(/^:root/, ".reader-pdf")
            : `:where(.reader-pdf) ${selector}`,
        );
      });
      return { code: sheet.toString(), map: null };
    },
  };
}

function pdfAssets(): Plugin {
  const pdfRoot = dirname(
    createRequire(import.meta.url).resolve("pdfjs-dist/package.json"),
  );
  const files = new Map([["LICENSE", join(pdfRoot, "LICENSE")]]);
  for (const folder of ["cmaps", "standard_fonts", "wasm", "iccs"]) {
    for (const file of readdirSync(join(pdfRoot, folder), {
      withFileTypes: true,
    })) {
      if (file.isFile() && !file.name.toLowerCase().includes("quickjs")) {
        files.set(`${folder}/${file.name}`, join(pdfRoot, folder, file.name));
      }
    }
  }
  return {
    name: "paperloom-pdf-assets",
    configureServer(server) {
      server.middlewares.use("/assets/pdfjs", (request, response, next) => {
        const key = request.url?.split("?", 1)[0].slice(1);
        const path = key && files.get(key);
        if (!path) return next();
        response.setHeader(
          "Content-Type",
          path.endsWith(".wasm")
            ? "application/wasm"
            : "application/octet-stream",
        );
        const stream = createReadStream(path);
        stream.on("error", next);
        response.on("close", () => stream.destroy());
        stream.pipe(response);
      });
    },
    generateBundle() {
      for (const [key, file] of files) {
        this.emitFile({
          type: "asset",
          fileName: `assets/pdfjs/${key}`,
          source: readFileSync(file),
        });
      }
    },
  };
}

// Compose mounts public/ read-only. Serve the same allowlisted package files
// directly in development and emit them under the same URLs for production.
function editorAssets(): Plugin {
  const root = dirname(createRequire(import.meta.url).resolve("vditor/package.json"));
  const files = new Map<string, string>();
  const add = (key: string) => files.set(key, join(root, key));
  [
    "LICENSE", "dist/index.css", "dist/index.min.js",
    "dist/js/i18n/zh_CN.js", "dist/js/i18n/en_US.js", "dist/js/icons/ant.js",
    "dist/js/lute/lute.min.js", "dist/css/content-theme/light.css", "dist/css/content-theme/dark.css",
    "dist/js/highlight.js/highlight.min.js", "dist/js/highlight.js/third-languages.js",
    "dist/js/highlight.js/styles/github.min.css", "dist/js/highlight.js/styles/github-dark.min.css",
    "dist/js/highlight.js/LICENSE",
  ].forEach(add);
  for (const folder of ["dist/js/katex", "dist/js/katex/fonts"]) {
    for (const entry of readdirSync(join(root, folder), {withFileTypes: true})) {
      if (entry.isFile()) add(folder + "/" + entry.name);
    }
  }
  const types: Record<string, string> = {
    js: "text/javascript", css: "text/css", woff2: "font/woff2",
    woff: "font/woff", ttf: "font/ttf",
  };
  return {
    name: "paperloom-editor-assets",
    configureServer(server) {
      server.middlewares.use("/vditor", (req, res, next) => {
        const file = files.get(req.url?.split("?",1)[0].slice(1) ?? "");
        if (!file) return next();
        res.setHeader("Content-Type", types[file.split(".").pop()!] ?? "text/plain");
        const stream = createReadStream(file);
        stream.on("error", next);
        res.on("close", () => stream.destroy());
        stream.pipe(res);
      });
    },
    generateBundle() {
      for (const [key,file] of files) {
        this.emitFile({type: "asset", fileName: "vditor/" + key, source: readFileSync(file)});
      }
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", ["API_PROXY_TARGET", "DEV_USE_POLLING"]);
  return {
    plugins: [react(), scopePdfViewerStyles(), pdfAssets(), editorAssets()],
    server: {
      proxy: {
        "/api": {
          target: env.API_PROXY_TARGET || "http://127.0.0.1:8091",
          changeOrigin: false,
        },
      },
      watch: { usePolling: env.DEV_USE_POLLING === "true" },
    },
  };
});
