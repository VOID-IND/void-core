import { ImageResponse } from "next/og";

export const alt = "VOID, the programmable workspace";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function Image() {
  return new ImageResponse(
    <div style={{ display: "flex", width: "100%", height: "100%", background: "#080808", color: "#fafafa",
      padding: 72, fontSize: 76, flexDirection: "column", justifyContent: "center", alignItems: "flex-start" }}>
      <div style={{ display: "flex", color: "#ffffff", fontSize: 28, marginBottom: 35, letterSpacing: 5 }}>VOID</div>
      <div style={{ display: "flex", fontWeight: 700, letterSpacing: -4, lineHeight: 1.02, maxWidth: 930 }}>A workspace you can build on.</div>
      <div style={{ display: "flex", fontSize: 26, marginTop: 30, color: "#bcbcbc" }}>Projects, applications, and authorized agents.</div>
    </div>, size,
  );
}
