import Link from "next/link";
import { localePath, type Locale } from "@/lib/locales";
import { messages } from "@/lib/messages";
export function SiteFooter({ locale }: { locale: Locale }) {
  const text = messages(locale);
  return (
    <footer className="site-footer">
      <span>© {new Date().getFullYear()} SUZENT</span>
      <Link href={localePath("/privacy", locale)}>{text.privacy}</Link>
      <a href={locale === "zh-Hans" ? "https://enoxian.com/zh-Hans/" : "https://enoxian.com/"}>
        {locale === "zh-Hans" ? "Enoxian：与智能体协作 ↗" : "Enoxian: collaborate with agents ↗"}
      </a>
      <a href="https://github.com/cyzus/suzent">GitHub ↗</a>
    </footer>
  );
}
