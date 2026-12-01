"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { useLocale, localePath } from "../locale";
import { getLandingShowcaseCopy } from "./landing-copy";
import styles from "./FeatureShowcase.module.css";

export function FeatureShowcase(): ReactNode {
  const locale = useLocale();
  const copy = getLandingShowcaseCopy(locale);

  return (
    <section
      id="capabilities"
      className={styles.section}
      aria-labelledby="features-heading"
    >
      <div className={styles.container}>
        <div className={styles.header}>
          <div className={styles.headerText}>
            <span className={styles.sectionEyebrow}>{copy.eyebrow}</span>
            <h2 id="features-heading" className={styles.heading}>
              {copy.heading}
            </h2>
          </div>
          <Link
            href={localePath(copy.docsHref, locale)}
            className={styles.docsLink}
          >
            {copy.docsLabel} ↗
          </Link>
        </div>

        <div className={styles.grid}>
          {copy.features.map((item) => (
            <article key={item.id} id={item.id} className={styles.item}>
              <div className={styles.itemMeta}>
                <span className={styles.eyebrow}>{item.eyebrow}</span>
                <h3 className={styles.title}>
                  <Link
                    href={localePath(item.href, locale)}
                    className={styles.titleLink}
                  >
                    <span>{item.title}</span>
                    <span className={styles.titleArrow} aria-hidden="true">
                      ↗
                    </span>
                  </Link>
                </h3>
                <p className={styles.description}>{item.description}</p>
              </div>
              <div className={styles.plateWrap}>
                <img
                  src={item.imageLight}
                  alt={item.imageAlt}
                  width={800}
                  height={800}
                  loading="eager"
                  decoding="sync"
                  className={styles.plateImgLight}
                />
                <img
                  src={item.imageDark}
                  alt={item.imageAlt}
                  width={800}
                  height={800}
                  loading="eager"
                  decoding="sync"
                  className={styles.plateImgDark}
                />
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
