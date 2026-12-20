import { Inter, JetBrains_Mono } from "next/font/google";
import "leaflet/dist/leaflet.css";
import "./globals.css";
import { Toaster } from "sonner";
import { AuthProvider, AuthGate } from "@/components/AuthProvider";

const inter = Inter({ subsets: ["latin"], variable: "--font-sans" });
const jetbrains = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono" });

export const metadata = {
  title: "AshrayAI — Find a safer night",
  description: "Find verified shelters, request help and coordinate winter response.",
  manifest: "/manifest.json",
};

export const viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#173e32",
};

export default function RootLayout({ children }) {
  return <html lang="en"><body className={`${inter.variable} ${jetbrains.variable} antialiased`}><AuthProvider><AuthGate>{children}</AuthGate></AuthProvider><Toaster position="top-center" richColors closeButton duration={3600} /></body></html>;
}
