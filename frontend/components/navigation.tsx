"use client";

import { useLanguage } from "../lib/language";

import Link from "next/link";
import { usePathname } from "next/navigation";

const navigation = [
  { path: "/workspace", label: "Sales Workspace" },
  { path: "/retrieval-lab", label: "Retrieval Lab" },
  { path: "/settings", label: "Settings" },
];

export function Navigation() {
  const { t, language, setLanguage } = useLanguage();
  const pathname = usePathname();
  return (
    <header className="topbar">
      <Link href="/workspace" className="brand">
        <span className="brand-mark" aria-hidden="true">T</span>
        {t("Technical Sales Copilot")}
      </Link>
      <nav aria-label={t("Main navigation")}>
        {navigation.map(({ path, label }) => (
          <Link href={path} key={path} aria-current={pathname === path ? "page" : undefined}>
            {t(label)}
          </Link>
        ))}
      </nav>
      <label className="language-picker">
        <span className="sr-only">{t("Language")}</span>
        <select value={language} onChange={event => setLanguage(event.target.value === "zh" ? "zh" : "en")}>
          <option value="en" lang="en">English</option>
          <option value="zh" lang="zh-CN">简体中文</option>
        </select>
      </label>
    </header>
  );
}
