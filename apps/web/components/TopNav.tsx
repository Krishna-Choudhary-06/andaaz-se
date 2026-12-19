"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { getApiBaseUrl } from "../lib/recipes";

export default function TopNav() {
  const pathname = usePathname();
  const isLiveApi = Boolean(getApiBaseUrl());

  const navItems = [
    { href: "/upload", label: "Upload Video", active: pathname.startsWith("/upload") },
    { href: "/jobs", label: "Live Jobs", active: pathname.startsWith("/jobs") },
    { href: "/recipes/R001", label: "Recipe Studio", active: pathname.startsWith("/recipes") },
  ];

  return (
    <header className="nav-header">
      <nav aria-label="Primary navigation" className="glass-nav">
        <Link className="brand-link" href="/">
          <div className="brand-icon" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
              <path
                d="M12 2.5C12 2.5 16.5 7.2 16.5 11.2C16.5 13.9 14.5 16 12 16C9.5 16 7.5 13.9 7.5 11.2C7.5 9.1 8.8 7 10.2 5.4C10.5 7.3 11.8 8.3 12 8.3C12.2 8.3 12.6 6.2 12 2.5Z"
                fill="currentColor"
              />
              <path
                d="M5 17.5C5 19.4 8.1 21 12 21C15.9 21 19 19.4 19 17.5H5Z"
                fill="currentColor"
                opacity="0.85"
              />
            </svg>
          </div>
          <span className="brand-title">Andaaz Se</span>
          <span className="brand-pill">From Dadi&apos;s Kitchen</span>
        </Link>

        <div className="nav-pills">
          {navItems.map((item) => (
            <Link
              aria-current={item.active ? "page" : undefined}
              className={item.active ? "nav-pill nav-pill-active" : "nav-pill"}
              href={item.href}
              key={item.href}
            >
              {item.label}
            </Link>
          ))}
        </div>

        <div className="nav-right">
          <div className={isLiveApi ? "status-pill status-pill-live" : "status-pill"}>
            <span className="pulse-dot" aria-hidden="true" />
            <span>{isLiveApi ? "AWS Live" : "Mock Mode"}</span>
          </div>
          <Link className="btn btn-primary btn-sm" href="/recipes/R001">
            Demo Recipe
          </Link>
        </div>
      </nav>
    </header>
  );
}
