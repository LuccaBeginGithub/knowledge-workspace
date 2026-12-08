"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const navigation = [
  { path: "/workspace", label: "Workspace" },
  { path: "/retrieval-lab", label: "Retrieval Lab" },
  { path: "/settings", label: "Settings" },
];

export function Navigation() {
  const pathname = usePathname();
  return (
    <header className="topbar">
      <Link href="/workspace" className="brand">
        <span className="brand-mark" aria-hidden="true">K</span>
        Knowledge Workspace
      </Link>
      <nav aria-label="Main navigation">
        {navigation.map(({ path, label }) => (
          <Link href={path} key={path} aria-current={pathname === path ? "page" : undefined}>
            {label}
          </Link>
        ))}
      </nav>
    </header>
  );
}
