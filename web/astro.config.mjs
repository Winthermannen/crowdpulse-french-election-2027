import react from "@astrojs/react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "astro/config";

// Where the site will be served, such as https://owner.github.io/repository/. The daily workflow
// sets it. Without it the links fit a server at the root, as `npm run preview` is.
const address = new URL(process.env.DASHBOARD_URL || "http://localhost/");

export default defineConfig({
  site: address.origin,
  base: address.pathname,
  outDir: "../site",
  trailingSlash: "always",
  integrations: [react()],
  vite: { plugins: [tailwindcss()] },
  devToolbar: { enabled: false },
});
