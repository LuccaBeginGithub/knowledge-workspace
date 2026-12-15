"use client";

import { createContext, useContext, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import chinese from "./zh.json";

type Language = "en" | "zh";
const dictionary: Record<string, string> = chinese;

function translate(language: Language, message: string, values?: Record<string, string | number>) {
  const template = language === "zh" ? dictionary[message] ?? message : message;
  return values ? template.replace(/\{(\w+)\}/g, (key, name) => String(values[name] ?? key)) : template;
}

function errorLabel(language: Language, message: string): string {
  const t = (key: string) => translate(language, key);
  if (language === "en" || dictionary[message]) return t(message);
  const run = message.match(/^(.*) \(status (\d+), request ID ([^)]+)\)$/);
  if (run) return `${errorLabel(language, run[1])}（状态 ${run[2]}，请求编号 ${run[3]}）`;
  const status = message.match(/^Request failed \((\d+)\)\.$/);
  if (status) return `请求失败（HTTP ${status[1]}）。`;
  const fetchStatus = message.match(/^The (?:site blocked the fetch or is temporarily unavailable \(HTTP (\d+)\)|URL returned HTTP (\d+))\.$/);
  if (fetchStatus) return `来源网站拒绝请求或暂时不可用（HTTP ${fetchStatus[1] ?? fetchStatus[2]}）。`;
  return `请求失败（${message}）`;
}

const LanguageContext = createContext<{
  language: Language; setLanguage: (language: Language) => void;
  t: (message: string, values?: Record<string, string | number>) => string;
  errorLabel: (message: string) => string;
} | null>(null);

export function LanguageProvider({ initial, children }: { initial: Language; children: ReactNode }) {
  const [language, update] = useState(initial);
  const router = useRouter();
  function setLanguage(next: Language) {
    document.cookie = `workspace-language=${next}; Path=/; Max-Age=31536000; SameSite=Lax`;
    document.documentElement.lang = next === "zh" ? "zh-CN" : "en";
    document.title = translate(next, "Technical Sales Copilot");
    update(next);
    router.refresh();
  }
  return <LanguageContext.Provider value={{ language, setLanguage,
    t: (key, values) => translate(language, key, values), errorLabel: message => errorLabel(language, message) }}>
    <div style={{ display: "contents" }} onInvalidCapture={event => {
      const field = event.target;
      if (!(field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement || field instanceof HTMLSelectElement)) return;
      field.setCustomValidity("");
      const validity = field.validity;
      let message = "Please enter a valid value.";
      if (validity.valueMissing) message = "Please fill out this field.";
      else if (field instanceof HTMLInputElement) {
        if (validity.typeMismatch && field.type === "url") message = "Please enter a URL.";
        if (validity.patternMismatch && field.pattern.startsWith("v[")) message = "Use a version such as v1 or v2.";
        if ((validity.rangeUnderflow || validity.rangeOverflow) && field.min && field.max) {
          field.setCustomValidity(translate(language, "Enter a value between {min} and {max}.", { min: field.min, max: field.max }));
          return;
        }
      }
      field.setCustomValidity(translate(language, message));
    }} onInputCapture={event => {
      const field = event.target;
      if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement || field instanceof HTMLSelectElement) {
        field.setCustomValidity("");
      }
    }}>{children}</div>
  </LanguageContext.Provider>;
}

export function useLanguage() {
  const language = useContext(LanguageContext);
  if (!language) throw new Error("Missing language provider");
  return language;
}
