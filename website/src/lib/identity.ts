// The Suzent organization publishes both Suzent and Enoxian. enoxian.com uses
// the same @id values, so search and answer engines join the two sites into
// one entity graph.
export const SUZENT_ORG_ID = "https://suzent.com/#organization";
export const ENOXIAN_SOFTWARE_ID = "https://enoxian.com/#software";

export const identity = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "Organization",
      "@id": SUZENT_ORG_ID,
      name: "Suzent",
      url: "https://suzent.com/",
      logo: "https://suzent.com/img/logo.svg",
      sameAs: ["https://github.com/cyzus/suzent", "https://github.com/suzent"],
    },
    {
      "@type": "SoftwareApplication",
      "@id": "https://suzent.com/#software",
      name: "Suzent",
      alternateName: [
        "The Sovereign AI Agent",
        "Sovereign AI Agent",
        "Sovereign Agent",
      ],
      description:
        "Suzent is a sovereign AI agent: an open-source, local-first agent whose identity, memory, skills, workspace, and runtime remain under your control, independent of any model or platform.",
      url: "https://suzent.com/",
      applicationCategory: "DeveloperApplication",
      operatingSystem: "Windows, macOS, Linux",
      codeRepository: "https://github.com/cyzus/suzent",
      downloadUrl: "https://github.com/cyzus/suzent/releases",
      license: "https://www.apache.org/licenses/LICENSE-2.0",
      isAccessibleForFree: true,
      offers: {
        "@type": "Offer",
        price: "0",
        priceCurrency: "USD",
      },
      featureList: [
        "Model-independent identity",
        "26 built-in model providers, OpenRouter, local models, and any OpenAI-compatible endpoint",
        "User-owned memory and skills",
        "Permissioned and sandboxed actions",
        "Portable agent state",
      ],
      keywords:
        "sovereign AI agent, sovereign agent, agent sovereignty, local-first AI agent, personal AI agent, self-hosted AI agent",
      about: { "@id": "https://suzent.com/sovereign#definedterm" },
      publisher: { "@id": SUZENT_ORG_ID },
      brand: { "@id": SUZENT_ORG_ID },
      isRelatedTo: { "@id": ENOXIAN_SOFTWARE_ID },
      sameAs: [
        "https://github.com/cyzus/suzent",
        "https://pypi.org/project/suzent/",
        "https://discord.gg/MkBDDbwPBK",
      ],
    },
    {
      "@type": "WebSite",
      "@id": "https://suzent.com/#website",
      name: "Suzent",
      alternateName: "The Sovereign AI Agent",
      url: "https://suzent.com/",
      about: { "@id": "https://suzent.com/#software" },
      publisher: { "@id": SUZENT_ORG_ID },
    },
    {
      "@type": "SoftwareApplication",
      "@id": ENOXIAN_SOFTWARE_ID,
      name: "Enoxian",
      description:
        "Enoxian is an open-source, peer-to-peer workspace where people and AI agents, including Suzent, share one folder, chat, and task board across their machines with no central server.",
      url: "https://enoxian.com/",
      applicationCategory: "DeveloperApplication",
      codeRepository: "https://github.com/suzent/enoxian",
      publisher: { "@id": SUZENT_ORG_ID },
    },
  ],
};
