import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "@livekit/components-styles";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains-mono",
});

export const metadata: Metadata = {
  metadataBase: new URL("https://voxora-gilt.vercel.app"),
  title: "Voxora — Real-Time AI/ML Voice Mock Interviewer",
  description:
    "Voice-first AI/ML mock interviewer powered by LiveKit, Deepgram Nova-3/Aura-2, and Groq with semantic turn detection, live latency waterfall telemetry, and quote-verified rubric grading.",
  openGraph: {
    title: "Voxora — Real-Time AI/ML Voice Mock Interviewer",
    description:
      "Semantic turn detection, live latency waterfall telemetry, and quote-verified rubric grading.",
    url: "https://voxora-gilt.vercel.app",
    siteName: "Voxora",
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
    title: "Voxora — Real-Time AI/ML Voice Mock Interviewer",
    description:
      "Semantic turn detection, live latency waterfall telemetry, and quote-verified rubric grading.",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${inter.variable} ${jetbrainsMono.variable} dark`}>
      <body className="min-h-screen font-sans antialiased selection:bg-teal-400/20 selection:text-teal-200">
        {children}
      </body>
    </html>
  );
}
