import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Navigation } from "../components/navigation";
import { cookies } from "next/headers";
import { LanguageProvider } from "../lib/language";
import "./globals.css";

async function selectedLanguage() {
  return (await cookies()).get("workspace-language")?.value === "zh" ? "zh" : "en";
}

export async function generateMetadata(): Promise<Metadata> {
  return { title: await selectedLanguage() === "zh" ? "技术销售助手" : "Technical Sales Copilot" };
}

export default async function RootLayout({ children }: { children: ReactNode }) {
  const language = await selectedLanguage();
  return (
    <html lang={language === "zh" ? "zh-CN" : "en"}>
      <body>
        <LanguageProvider initial={language}>
          <Navigation />
          {children}
        </LanguageProvider>
      </body>
    </html>
  );
}
