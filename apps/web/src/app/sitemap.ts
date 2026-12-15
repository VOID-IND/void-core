import type { MetadataRoute } from "next";
import { articles, hrefFor, origin } from "@/lib/public/content";

export default function sitemap(): MetadataRoute.Sitemap {
  return ["/", "/about", "/features", "/privacy", "/terms", "/developers", "/marketplace", "/docs", "/docs/human", "/docs/agents", ...articles.map(hrefFor)]
    .map(path => ({ url: origin + path }));
}
