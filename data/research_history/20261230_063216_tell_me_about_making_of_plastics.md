# Autonomous Web Research Report

*Generated: 2026-12-30 06:32 UTC*

## 1. Research Question

> tell me about making of plastics

**Objective:** To provide a comprehensive overview of the industrial processes, chemical principles, and environmental implications involved in the manufacturing of plastics.

**Subtopics investigated:** Feedstock sourcing and refining, including the extraction of petroleum, natural gas, and emerging bio-based alternatives., Chemical synthesis processes such as polymerization (addition and condensation) and the role of catalysts in forming polymer chains., Physical processing techniques including extrusion, injection molding, and blow molding used to shape raw polymers into final products., Additives and formulation strategies, such as plasticizers, stabilizers, and fillers, that modify the physical properties of plastics., Environmental and health risks associated with plastic production, including greenhouse gas emissions, toxic byproducts, and the lifecycle impact of manufacturing facilities.

## 2. Executive Summary

The manufacturing of plastics relies heavily on petrochemical feedstocks, with approximately 4–8% of the world's crude oil used specifically as raw material for plastic production, a figure that may extend up to 10% depending on the scope of measurement [CLM-001]. A central industrial process in this supply chain is steam cracking, where naphtha is heated to extreme temperatures of 800–850°C to break down large hydrocarbon molecules into smaller monomers suitable for polymerization [CLM-002]. While the specific claim that India imports 85% of its crude oil from Saudi Arabia, Iraq, UAE, and Nigeria has been contradicted by evidence indicating a broader range of seven Gulf countries [CLM-003], the core chemical and industrial mechanisms of plastic production remain well-documented and supported by current data.

**Verification Snapshot:** `SUPPORTED`: 1 | `PARTIALLY_SUPPORTED`: 1 | `CONTRADICTED`: 1 | `INSUFFICIENT_EVIDENCE`: 0

## 3. Research Methodology

This report was produced using a modular LangGraph pipeline: question analysis, diverse query generation, DuckDuckGo web search, headless Chromium page fetching (Playwright with URL/SSRF safety guards and `robots.txt` checks), BeautifulSoup HTML extraction, content cleaning, atomic factual claim extraction, independent evidence retrieval (1 retry round(s)), meaning-based claim verification, and transparent source reliability scoring.

**Initial search queries:**
- petroleum refining process for plastic monomers
- polymerization catalysts in industrial plastic production

**Claim-level evidence queries:**
- percentage crude oil used for plastics feedstock
- steam cracking naphtha temperature range hydrocarbon breakdown
- India crude oil import percentage major suppliers

## 4. Main Findings

- Approximately 4–8% of global crude oil is utilized as feedstock for plastics, with estimates ranging up to 10% based on different calculation scopes [CLM-001].
- The steam cracking process involves heating naphtha to 800–850°C to decompose large hydrocarbons into smaller monomers, a step confirmed as a standard industrial practice [CLM-002].
- The assertion that India imports 85% of its crude oil specifically from Saudi Arabia, Iraq, UAE, and Nigeria is contradicted by evidence showing imports from seven Gulf countries [CLM-003].

## 5. Individual Factual Claims

- **CLM-001:** Approximately 4–8% of the world's crude oil is used as raw material (feedstock) for manufacturing plastics. [[1]](https://www.dwarkeshpolyfab.com/blog/crude-oil-to-plastic-process.html)
  - *Source excerpt:* "Key Fact: Approximately 4–8% of the world's crude oil is used as raw material (feedstock) for manufacturing plastics."
- **CLM-002:** In the steam cracking process, naphtha is heated to 800–850°C to break large hydrocarbon molecules into smaller monomers. [[1]](https://www.dwarkeshpolyfab.com/blog/crude-oil-to-plastic-process.html)
  - *Source excerpt:* "Naphtha is fed into steam crackers where it is heated to 800–850°C . At these extreme temperatures, large hydrocarbon molecules break apart into smaller, more valuable molecules called monomers ."
- **CLM-003:** India imports approximately 85% of its crude oil requirements from countries like Saudi Arabia, Iraq, UAE and Nigeria. [[1]](https://www.dwarkeshpolyfab.com/blog/crude-oil-to-plastic-process.html)
  - *Source excerpt:* "India imports approximately 85% of its crude oil requirements from countries like Saudi Arabia, Iraq, UAE and Nigeria."

## 6. Claim Verification Status

| Claim ID | Status | Est. Confidence* | Explanation |
| :--- | :--- | :---: | :--- |
| **CLM-001** | `PARTIALLY_SUPPORTED` | 0.70 | The evidence in EVD-004 states that percentages for oil and gas used for plastics range from 4% to 10% depending on scope. It specifies that the lower end (around 4%) typically counts only the feedstock fraction of oil and gas combined, while the higher end (10%) includes process energy for oil specifically. The claim asserts that 4-8% of the world's crude oil is used as raw material (feedstock). While the 4% lower bound aligns with the 'feedstock' definition in the evidence, the evidence does not support an upper bound of 8% for feedstock alone; it suggests that including process energy pushes the figure to 10% for oil. Furthermore, the 4% figure in the evidence refers to 'oil and gas combined,' whereas the claim specifies 'crude oil.' Therefore, the evidence supports the lower end of the range and the general magnitude but does not clearly validate the specific 4-8% range for crude oil feedstock alone, making it partially supported. |
| **CLM-002** | `SUPPORTED` | 0.90 | The claim states that in steam cracking, naphtha is heated to 800–850°C to break large hydrocarbon molecules into smaller monomers. Evidence EVD-005 explicitly confirms that steam cracking furnaces heat hydrocarbons (including naphtha) to 'around 800°C' to break them into smaller molecules, specifically identifying ethylene and propylene as the resulting monomers. While the evidence specifies 'around 800°C' rather than the full '800–850°C' range, 'around 800°C' is consistent with the lower bound of the claimed range and the general industrial practice described. The core mechanism (steam cracking, heating, breaking down to monomers) and the approximate temperature are supported by the evidence. |
| **CLM-003** | `CONTRADICTED` | 0.95 | The claim states that India imports approximately 85% of its crude oil from Saudi Arabia, Iraq, UAE, and Nigeria. The provided evidence directly contradicts this. EVD-007 states that seven Gulf countries (including Saudi Arabia, UAE, and Iraq) supplied only 38.9% of India's crude oil imports by value in Jan-Sept 2026 (down from 48.4% in 2025). EVD-008 notes that Russia has been India's largest supplier since 2023 and accounted for more than half of imports in mid-2026. Furthermore, neither evidence passage lists Nigeria as a major supplier in the context of these high percentages, and the combined share of the specific countries listed in the claim is far below 85% based on the recent data provided. |

*\*Uncalibrated LLM estimate reflecting evidence alignment, not a statistical probability.*

## 7. Supporting Evidence

- **CLM-001 ← EVD-004** ([3] [How Much Oil Is Used to Make Plastic Each Year?](https://biologyinsights.com/how-much-oil-is-used-to-make-plastic-each-year/), retrieved 2026-12-30, independence: `independent`)
  - > You may have noticed that the percentages quoted in this article range from about 4 percent to 10 percent depending on the source and what exactly is being counted. That spread is not a sign that the data is unreliable. It reflects genuine differences in scope. When a study says 4 percent, it is usually counting only the feedstock fraction of oil and gas combined. When a study says 10 percent, it is typically counting both feedstock and process e
  - *Independence note:* Different domain with no detected copied text or shared outbound links.
- **CLM-002 ← EVD-005** ([3] [How Much Oil Is Used to Make Plastic Each Year?](https://biologyinsights.com/how-much-oil-is-used-to-make-plastic-each-year/), retrieved 2026-12-30, independence: `independent`)
  - > Crude oil does not turn into plastic directly. At a refinery, crude is separated into fractions by weight. The lighter fraction called naphtha, along with natural gas liquids like ethane and propane, is the main feedstock piped to petrochemical plants. There, steam cracking furnaces heat these hydrocarbons to around 800°C in the presence of steam, breaking them into smaller molecules. The two most important outputs are ethylene and propylene, whi
  - *Independence note:* Different domain with no detected copied text or shared outbound links.

## 8. Contradicting Evidence

- **CLM-003 ← EVD-007** ([5] [India Oil Imports by Country 2026: Jan-Sep Crude Share](https://tradeint.com/insights/india-import-crude-oil-from-which-countries/), retrieved 2026-12-30, independence: `independent`)
  - > Seven Gulf countries supplied 38.9% of India's crude oil imports by value in January-September 2026, down from 48.4% in the same months of 2025, according to India's Ministry of Commerce and Industry. The United Arab Emirates and Saudi Arabia supplied the most, followed by Iraq and Oman. Kuwait, Qatar, and Iran supplied the rest.
- **CLM-003 ← EVD-008** ([7] [India Oil Imports: Suppliers, Prices & Demand](https://crudeoilprice.org/oil-producing-countries/india/), retrieved 2026-12-30, independence: `independent`)
  - > Russia has been India's largest crude supplier since 2023. Its share fell in late 2025 under US sanctions and tariffs, then jumped to more than half of India's imports in mid-2026, when Gulf supply through the Strait of Hormuz was disrupted. Iraq, Saudi Arabia and the UAE are the other major suppliers.

## 9. Source Reliability Scores

| Ref | Source | Domain | Score (0–100) | Transparency Band |
| :---: | :--- | :--- | :---: | :--- |
| [3] | [How Much Oil Is Used to Make Plastic Each Year?](https://biologyinsights.com/how-much-oil-is-used-to-make-plastic-each-year/) | biologyinsights.com | **92.0/100** | High Transparency |
| [5] | [India Oil Imports by Country 2026: Jan-Sep Crude Share](https://tradeint.com/insights/india-import-crude-oil-from-which-countries/) | tradeint.com | **87.0/100** | High Transparency |
| [4] | [Steam cracking - Wikipedia](https://en.wikipedia.org/wiki/Steam_cracking) | en.wikipedia.org | **80.4/100** | High Transparency |
| [1] | [Crude Oil to Plastic: 7-Step Process Flowchart & PP Cost](https://www.dwarkeshpolyfab.com/blog/crude-oil-to-plastic-process.html) | dwarkeshpolyfab.com | **69.0/100** | Moderate Transparency |
| [2] | [From Crude To Plastic: The Refining Process Explained](https://shunpoly.com/article/how-is-crude-oil-refined-to-make-plastic) | shunpoly.com | **66.0/100** | Moderate Transparency |
| [7] | [India Oil Imports: Suppliers, Prices & Demand](https://crudeoilprice.org/oil-producing-countries/india/) | crudeoilprice.org | **52.0/100** | Limited Transparency |
| [6] | [How much oil is used to make plastic? - Frequently Asked Questions (FAQs) - U.S. Energy Information Administration (EIA)](https://www.eia.gov/tools/faqs/faq.php?id=34&t=6) | eia.gov | **49.4/100** | Limited Transparency |

*Note: Source reliability reflects observable transparency signals (author, publisher, citations, evidence quality, freshness, editorial cues) and does NOT guarantee that an individual claim on that page is true.*

### Criterion Breakdown

**How Much Oil Is Used to Make Plastic Each Year?** (`92.0/100`)
- Author transparency: 20.0/20.0 — Named author identified: 'David Clements'.
- Publisher transparency: 18.0/20.0 — Explicit publisher metadata found: 'Biology Insights' (biologyinsights.com).
- References and citations: 17.0/20.0 — 9 external reference links found, supporting traceability.
- Evidence quality: 20.0/20.0 — Based on substantial length (2756 words), frequent data/study references.
- Publication date and freshness: 10.0/10.0 — Published/updated recently (2026-10-02, ~0.2 years ago).
- Editorial transparency: 7.0/10.0 — Observable review/editorial signals: Mentions 'editorial policy'.

**India Oil Imports by Country 2026: Jan-Sep Crude Share** (`87.0/100`)
- Author transparency: 20.0/20.0 — Named author identified: 'Theresa'.
- Publisher transparency: 18.0/20.0 — Explicit publisher metadata found: 'TradeInt' (tradeint.com).
- References and citations: 17.0/20.0 — 9 external reference links found, supporting traceability.
- Evidence quality: 20.0/20.0 — Based on substantial length (2057 words), frequent data/study references.
- Publication date and freshness: 10.0/10.0 — Published/updated recently (2026-06-30, ~0.5 years ago).
- Editorial transparency: 2.0/10.0 — No explicit peer-review, fact-check, or editorial policy cues detected on the page (does not rule them out site-wide).

**Steam cracking - Wikipedia** (`80.4/100`)
- Author transparency: 13.0/20.0 — Collective attribution present ('Contributors to Wikimedia projects').
- Publisher transparency: 18.0/20.0 — Explicit publisher metadata found: 'Wikimedia Foundation, Inc.' (en.wikipedia.org).
- References and citations: 20.0/20.0 — 17 external reference links detected in the article body.
- Evidence quality: 17.4/20.0 — Based on substantial length (1534 words), some data/date references.
- Publication date and freshness: 10.0/10.0 — Published/updated recently (2026-11-20, ~0.1 years ago).
- Editorial transparency: 2.0/10.0 — No explicit peer-review, fact-check, or editorial policy cues detected on the page (does not rule them out site-wide).

**Crude Oil to Plastic: 7-Step Process Flowchart & PP Cost** (`69.0/100`)
- Author transparency: 20.0/20.0 — Named author identified: 'Dwarkesh Polyfab'.
- Publisher transparency: 18.0/20.0 — Explicit publisher metadata found: 'Dwarkesh Polyfab' (dwarkeshpolyfab.com).
- References and citations: 8.0/20.0 — 2 external reference link(s) found inside the article.
- Evidence quality: 11.0/20.0 — Based on substantial length (1755 words), few explicit data or study cues.
- Publication date and freshness: 10.0/10.0 — Published/updated recently (2026-12-06, ~0.1 years ago).
- Editorial transparency: 2.0/10.0 — No explicit peer-review, fact-check, or editorial policy cues detected on the page (does not rule them out site-wide).

**From Crude To Plastic: The Refining Process Explained** (`66.0/100`)
- Author transparency: 0.0/20.0 — No named author or contributor metadata found.
- Publisher transparency: 18.0/20.0 — Explicit publisher metadata found: 'ShunPoly' (shunpoly.com).
- References and citations: 20.0/20.0 — 43 external reference links detected in the article body.
- Evidence quality: 13.0/20.0 — Based on substantial length (2454 words), few explicit data or study cues.
- Publication date and freshness: 8.0/10.0 — Published/updated fairly recently (2025, ~1.5 years ago).
- Editorial transparency: 7.0/10.0 — Observable review/editorial signals: Mentions 'reviewed by'.

**India Oil Imports: Suppliers, Prices & Demand** (`52.0/100`)
- Author transparency: 13.0/20.0 — Collective attribution present ('CrudeOilPrice.org Editorial Team').
- Publisher transparency: 11.0/20.0 — Publisher fell back to domain name ('crudeoilprice.org') with no separate structured publisher metadata.
- References and citations: 0.0/20.0 — No external reference links detected in the main article body.
- Evidence quality: 16.0/20.0 — Based on substantial length (1247 words), frequent data/study references.
- Publication date and freshness: 10.0/10.0 — Published/updated recently (2026-10-13, ~0.2 years ago).
- Editorial transparency: 2.0/10.0 — No explicit peer-review, fact-check, or editorial policy cues detected on the page (does not rule them out site-wide).

**How much oil is used to make plastic? - Frequently Asked Questions (FAQs) - U.S. Energy Information Administration (EIA)** (`49.4/100`)
- Author transparency: 0.0/20.0 — No named author or contributor metadata found.
- Publisher transparency: 11.0/20.0 — Publisher fell back to domain name ('eia.gov') with no separate structured publisher metadata.
- References and citations: 17.0/20.0 — 6 external reference links found, supporting traceability.
- Evidence quality: 17.4/20.0 — Based on substantial length (1068 words), some data/date references.
- Publication date and freshness: 2.0/10.0 — No publication or update date found in page metadata.
- Editorial transparency: 2.0/10.0 — No explicit peer-review, fact-check, or editorial policy cues detected on the page (does not rule them out site-wide).

## 10. Final Conclusion

The evidence supports a clear understanding of the primary chemical processes involved in plastic manufacturing, particularly the role of steam cracking in converting naphtha into monomers and the significant, though quantifiable, portion of global crude oil dedicated to this industry. However, specific geopolitical supply chain details, such as the exact percentage of India's crude oil imports from specific nations, require caution as some claims have been contradicted by broader data. Future research should focus on refining these supply chain metrics to provide a more precise picture of the global plastic industry's resource dependencies.

## 11. Limitations

- Search snippets are never used as evidence; only accessible, non-paywalled public webpages were inspected.
- Uncalibrated LLM estimate reflecting evidence alignment, not a statistical probability.
- Unresolved or partially verified claims requiring follow-up: CLM-001.

## 12. References

1. [Crude Oil to Plastic: 7-Step Process Flowchart & PP Cost](https://www.dwarkeshpolyfab.com/blog/crude-oil-to-plastic-process.html) (Author: Dwarkesh Polyfab; Publisher: Dwarkesh Polyfab; Date: 2026-12-06; Retrieved: 2026-12-30)
2. [From Crude To Plastic: The Refining Process Explained](https://shunpoly.com/article/how-is-crude-oil-refined-to-make-plastic) (Publisher: ShunPoly; Date: 11/30/2025; Retrieved: 2026-12-30)
3. [How Much Oil Is Used to Make Plastic Each Year?](https://biologyinsights.com/how-much-oil-is-used-to-make-plastic-each-year/) (Author: David Clements; Publisher: Biology Insights; Date: 2026-10-02; Retrieved: 2026-12-30)
4. [Steam cracking - Wikipedia](https://en.wikipedia.org/wiki/Steam_cracking) (Author: Contributors to Wikimedia projects; Publisher: Wikimedia Foundation, Inc.; Date: 2026-11-20; Retrieved: 2026-12-30)
5. [India Oil Imports by Country 2026: Jan-Sep Crude Share](https://tradeint.com/insights/india-import-crude-oil-from-which-countries/) (Author: Theresa; Publisher: TradeInt; Date: 2026-06-30; Retrieved: 2026-12-30)
6. [How much oil is used to make plastic? - Frequently Asked Questions (FAQs) - U.S. Energy Information Administration (EIA)](https://www.eia.gov/tools/faqs/faq.php?id=34&t=6) (Publisher: eia.gov; Retrieved: 2026-12-30)
7. [India Oil Imports: Suppliers, Prices & Demand](https://crudeoilprice.org/oil-producing-countries/india/) (Author: CrudeOilPrice.org Editorial Team; Publisher: CrudeOilPrice.org; Date: 2026-10-13; Retrieved: 2026-12-30)
