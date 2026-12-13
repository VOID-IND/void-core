import type { MetadataRoute } from "next";
import { origin } from "@/lib/public/content";

export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", allow: "/", disallow: ["/dashboard", "/share/", "/login", "/register", "/join/", "/onboarding/", "/verify-email", "/oauth/"] },
    sitemap: origin + "/sitemap.xml" };
}
