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

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", ["API_PROXY_TARGET", "DEV_USE_POLLING"]);
  return {
    plugins: [react(), scopePdfViewerStyles(), pdfAssets()],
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
