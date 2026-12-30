# Autonomous Web Research Report

*Generated: 2026-12-30 06:22 UTC*

## 1. Research Question

> so which treatment is better for acne

**Objective:** To determine the most effective acne treatment by comparing the efficacy, safety, and suitability of various therapeutic modalities across different acne severities and patient demographics.

**Subtopics investigated:** Comparative efficacy of first-line topical agents (retinoids, benzoyl peroxide, antibiotics) versus systemic therapies (oral antibiotics, isotretinoin) for mild to moderate acne., Long-term outcomes, relapse rates, and cost-effectiveness of different treatment regimens, including the role of combination therapies., Safety profiles, adverse effects, and contraindications of major acne treatments, with specific focus on teratogenicity risks of isotretinoin and antibiotic resistance., Treatment guidelines and evidence-based recommendations for severe or nodulocystic acne, including the timing and necessity of systemic intervention., Patient-specific factors influencing treatment selection, such as skin type, hormonal influences, age, and the impact of lifestyle or cosmetic adjuncts.

## 2. Executive Summary

This report evaluates the comparative efficacy of acne treatments based on verified clinical evidence. The most robust finding is that oral isotretinoin is identified as the most effective treatment for acne vulgaris in a network meta-analysis of 221 randomized controlled trials [CLM-004]. Additionally, the official labeling for isotretinoin (Accutane) confirms that a single course of 15 to 20 weeks can result in complete and prolonged remission in many patients [CLM-002]. While isotretinoin is indicated for severe cases, the specific regulatory definition regarding nodule size remains partially unverified [CLM-001], and the status of topical tretinoin as a first-line treatment lacks sufficient evidence in the provided sources [CLM-003].

**Verification Snapshot:** `SUPPORTED`: 1 | `PARTIALLY_SUPPORTED`: 2 | `CONTRADICTED`: 0 | `INSUFFICIENT_EVIDENCE`: 1

## 3. Research Methodology

This report was produced using a modular LangGraph pipeline: question analysis, diverse query generation, DuckDuckGo web search, headless Chromium page fetching (Playwright with URL/SSRF safety guards and `robots.txt` checks), BeautifulSoup HTML extraction, content cleaning, atomic factual claim extraction, independent evidence retrieval (1 retry round(s)), meaning-based claim verification, and transparent source reliability scoring.

**Initial search queries:**
- comparing topical retinoids versus oral isotretinoin efficacy
- acne treatment guidelines severe nodulocystic evidence
- long-term relapse rates acne combination therapy

**Claim-level evidence queries:**
- isotretinoin FDA approved indication severe nodular acne
- Accutane label 15 to 20 weeks remission
- topical tretinoin FDA approved acne first-line
- isotretinoin network meta-analysis acne most effective
- tretinoin FDA approved acne first-line treatment

## 4. Main Findings

- Oral isotretinoin was found to be the most effective treatment for acne vulgaris in a network meta-analysis of 221 randomized controlled trials [CLM-004].
- The Accutane label states that a single course of isotretinoin therapy for 15 to 20 weeks results in complete and prolonged remission in many patients [CLM-002].
- Isotretinoin is approved for severe acne that has not responded to conventional therapy, though the specific definition of 'inflammatory nodules 5 mm or larger' is not verified in the provided evidence [CLM-001].
- There is insufficient evidence in the provided sources to confirm that topical tretinoin is explicitly approved in the United States or designated as a first-line treatment by a 2019 systematic review [CLM-003].
- The specific quantitative statistic of a 'mean difference of 48.41 in percentage reduction of total lesion count' for isotretinoin is not verified in the provided evidence, though the qualitative ranking of isotretinoin as the most effective treatment is supported [CLM-004].

## 5. Individual Factual Claims

- **CLM-001:** Isotretinoin is approved only for severe recalcitrant nodular acne, defined as inflammatory nodules 5 mm or larger, in patients who have not responded to conventional therapy including systemic antibiotics. [[1]](https://healthrx.com/compare-skin-hair-aesthetics-rx/tretinoin-vs-isotretinoin--efficacy)
  - *Source excerpt:* "Isotretinoin is an oral capsule approved only for severe recalcitrant nodular acne: inflammatory nodules 5 mm or larger, in non-pregnant patients who have not responded to conventional therapy including systemic antibiotics"
- **CLM-002:** The Accutane label states that a single course of isotretinoin therapy for 15 to 20 weeks has been shown to result in complete and prolonged remission of disease in many patients. [[1]](https://healthrx.com/compare-skin-hair-aesthetics-rx/tretinoin-vs-isotretinoin--efficacy)
  - *Source excerpt:* "The Accutane label states that 'a single course of therapy for 15 to 20 weeks has been shown to result in complete and prolonged remission of disease in many patients'"
- **CLM-003:** Topical tretinoin is approved in the United States for acne vulgaris, which a 2019 systematic review describes as a first-line treatment for the condition. [[1]](https://healthrx.com/compare-skin-hair-aesthetics-rx/tretinoin-vs-isotretinoin--efficacy)
  - *Source excerpt:* "Tretinoin is a topical retinoid, and it is one of the topical retinoids approved in the United States for acne vulgaris, a class a 2019 systematic review describes as first-line treatment for the condition"
- **CLM-004:** In a network meta-analysis of 221 randomized controlled trials, oral isotretinoin was found to be the most effective treatment for acne vulgaris, with a mean difference of 48.41 in percentage reduction of total lesion count. [[2]](https://pmc.ncbi.nlm.nih.gov/articles/PMC10365865/)
  - *Source excerpt:* "The most effective treatment was oral isotretinoin (mean difference [MD] = 48.41; P = 1.00)"

## 6. Claim Verification Status

| Claim ID | Status | Est. Confidence* | Explanation |
| :--- | :--- | :---: | :--- |
| **CLM-001** | `PARTIALLY_SUPPORTED` | 0.85 | The evidence supports the general indication that isotretinoin is approved for severe acne that has not responded to other treatments (EVD-008) and mentions severe nodular acne in the context of recurrence (EVD-007). However, the specific definition of 'inflammatory nodules 5 mm or larger' is not present in the provided evidence passages. Therefore, the claim is partially supported as the specific metric is unverified. |
| **CLM-002** | `SUPPORTED` | 0.95 | The claim states that the Accutane label specifies a single course of 15 to 20 weeks results in complete and prolonged remission in many patients. Evidence EVD-005 explicitly quotes the Accutane label as stating: 'a single course of 15 to 20 weeks has been shown to result in complete and prolonged remission of disease in many patients.' This matches the claim's wording and details exactly. Although EVD-005 is flagged as a possible reprint, the specific attribution to the 'Accutane label' within the text provides direct verification of the claim's content. |
| **CLM-003** | `INSUFFICIENT_EVIDENCE` | 0.95 | The provided evidence passage (EVD-003) describes the methodology of a network meta-analysis, specifically mentioning the pooling of 'topical retinoids' as a treatment type. However, it does not explicitly name 'tretinoin', nor does it state that tretinoin is 'approved in the United States' or that it is a 'first-line treatment' according to a '2019 systematic review'. The passage is a methods section excerpt and lacks the specific clinical conclusions or regulatory details required to verify the claim. |
| **CLM-004** | `PARTIALLY_SUPPORTED` | 0.85 | The evidence supports the core claim that a network meta-analysis of 221 randomized controlled trials found oral isotretinoin to be the most effective treatment for acne vulgaris (EVD-006). However, the specific quantitative detail regarding the 'mean difference of 48.41 in percentage reduction of total lesion count' is not present in the provided evidence passages. EVD-004 discusses a different study (2019, 54 trials) and does not contain the specific statistic. Therefore, the claim is partially supported as the specific numerical value remains unverified by the provided text. |

*\*Uncalibrated LLM estimate reflecting evidence alignment, not a statistical probability.*

## 7. Supporting Evidence

- **CLM-001 ← EVD-008** ([4] [Isotretinoin (Accutane): iPLEDGE and How Many Months | PFB](https://www.pharmafactbase.com/medicines/isotretinoin/), retrieved 2026-12-30, independence: `independent`)
  - > Isotretinoin is approved for severe acne that has not responded to other treatments.
  - *Independence note:* Different domain with no detected copied text or shared outbound links.
- **CLM-001 ← EVD-007** ([3] [Accutane Before and After Results: What the Label and AAD Say | The Goal Is Clear](https://thegoalisclear.com/blog/accutane-before-and-after-results), retrieved 2026-12-30, independence: `independent`)
  - > Yes, acne can return after a course. The label says a single course has been shown to give complete and prolonged remission in many patients. It also says a second course, if needed, should not start until at least 8 weeks after the first. A second course may be started after two months or more off therapy if severe nodular acne persists or recurs.
  - *Independence note:* Different domain with no detected copied text or shared outbound links.
- **CLM-002 ← EVD-005** ([3] [Accutane Before and After Results: What the Label and AAD Say | The Goal Is Clear](https://thegoalisclear.com/blog/accutane-before-and-after-results), retrieved 2026-12-30, independence: `possible_reprint`)
  - > Quick answer: The sources we checked describe isotretinoin results as a course with a rough length, not a calendar of milestones. The Accutane® label says a single course of 15 to 20 weeks has been shown to result in complete and prolonged remission of disease in many patients. The American Academy of Dermatology (AAD) says one course takes about four to five months and often results in prolonged clearance of acne, which can be permanent for some
  - *Independence note:* High wording overlap (58%) suggests copied or syndicated reporting.
- **CLM-004 ← EVD-006** ([6] [Network Meta-analysis: Oral Isotretinoin Is the Most Effective Acne Treatment](https://practicaldermatology.com/news/network-meta-analysis-oral-isotretinoin-is-the-most-effective-acne-treatment/2461888/), retrieved 2026-12-30, independence: `independent`)
  - > Oral isotretinoin, followed by topical antibiotic, benzoyl peroxide and retinoid, are most effective acne treatments, according to a network meta-analysis of 221 randomized controlled trials.
  - *Independence note:* Different domain with no detected copied text or shared outbound links.

## 8. Contradicting Evidence

No contradicting evidence passages were identified in retrieved sources.

## 9. Source Reliability Scores

| Ref | Source | Domain | Score (0–100) | Transparency Band |
| :---: | :--- | :--- | :---: | :--- |
| [3] | [Accutane Before and After Results: What the Label and AAD Say \| The Goal Is Clear](https://thegoalisclear.com/blog/accutane-before-and-after-results) | thegoalisclear.com | **92.0/100** | High Transparency |
| [1] | [Tretinoin vs Accutane (Isotretinoin): Head-to-Head Efficacy](https://healthrx.com/compare-skin-hair-aesthetics-rx/tretinoin-vs-isotretinoin--efficacy) | healthrx.com | **83.0/100** | High Transparency |
| [4] | [Isotretinoin (Accutane): iPLEDGE and How Many Months \| PFB](https://www.pharmafactbase.com/medicines/isotretinoin/) | pharmafactbase.com | **73.0/100** | Moderate Transparency |
| [6] | [Network Meta-analysis: Oral Isotretinoin Is the Most Effective Acne Treatment](https://practicaldermatology.com/news/network-meta-analysis-oral-isotretinoin-is-the-most-effective-acne-treatment/2461888/) | practicaldermatology.com | **68.5/100** | Moderate Transparency |
| [2] | [Comparative Efficacy of Pharmacological Treatments for Acne Vulgaris: A Network Meta-Analysis of 221 Randomized Controlled Trials](https://pmc.ncbi.nlm.nih.gov/articles/PMC10365865/) | pmc.ncbi.nlm.nih.gov | **62.0/100** | Moderate Transparency |
| [5] | [Checking your browser - reCAPTCHA](https://pubmed.ncbi.nlm.nih.gov/37487721/) | pubmed.ncbi.nlm.nih.gov | **18.0/100** | Low Transparency |

*Note: Source reliability reflects observable transparency signals (author, publisher, citations, evidence quality, freshness, editorial cues) and does NOT guarantee that an individual claim on that page is true.*

### Criterion Breakdown

**Accutane Before and After Results: What the Label and AAD Say | The Goal Is Clear** (`92.0/100`)
- Author transparency: 20.0/20.0 — Named author identified: 'https://thegoalisclear.com/about'.
- Publisher transparency: 18.0/20.0 — Explicit publisher metadata found: 'TheGoalIsClear' (thegoalisclear.com).
- References and citations: 17.0/20.0 — 7 external reference links found, supporting traceability.
- Evidence quality: 20.0/20.0 — Based on substantial length (2507 words), frequent data/study references.
- Publication date and freshness: 10.0/10.0 — Published/updated recently (2026-06-25, ~0.5 years ago).
- Editorial transparency: 7.0/10.0 — Observable review/editorial signals: Mentions 'reviewed by'.

**Tretinoin vs Accutane (Isotretinoin): Head-to-Head Efficacy** (`83.0/100`)
- Author transparency: 13.0/20.0 — Collective attribution present ('HealthRX.com Editorial Team').
- Publisher transparency: 11.0/20.0 — Publisher fell back to domain name ('healthrx.com') with no separate structured publisher metadata.
- References and citations: 20.0/20.0 — 26 external reference links detected in the article body.
- Evidence quality: 20.0/20.0 — Based on substantial length (2712 words), frequent data/study references.
- Publication date and freshness: 10.0/10.0 — Published/updated recently (2026-06-12, ~0.6 years ago).
- Editorial transparency: 9.0/10.0 — Observable review/editorial signals: Mentions 'corrections policy'; Mentions 'editorial policy'; Mentions 'medically reviewed'.

**Isotretinoin (Accutane): iPLEDGE and How Many Months | PFB** (`73.0/100`)
- Author transparency: 20.0/20.0 — Named author identified: 'PharmaFactBase Fact Desk'.
- Publisher transparency: 18.0/20.0 — Explicit publisher metadata found: 'PharmaFactBase Fact Desk' (pharmafactbase.com).
- References and citations: 13.0/20.0 — 4 external reference links found inside the article.
- Evidence quality: 10.0/20.0 — Based on moderate length (370 words), few explicit data or study cues.
- Publication date and freshness: 10.0/10.0 — Published/updated recently (2026-12-30, ~0.0 years ago).
- Editorial transparency: 2.0/10.0 — No explicit peer-review, fact-check, or editorial policy cues detected on the page (does not rule them out site-wide).

**Network Meta-analysis: Oral Isotretinoin Is the Most Effective Acne Treatment** (`68.5/100`)
- Author transparency: 13.0/20.0 — Collective attribution present ('PracticalDermatology Editorial Team').
- Publisher transparency: 18.0/20.0 — Explicit publisher metadata found: 'PracticalDermatology' (practicaldermatology.com).
- References and citations: 13.0/20.0 — 3 external reference links found inside the article.
- Evidence quality: 17.0/20.0 — Based on moderate length (632 words), frequent data/study references.
- Publication date and freshness: 5.5/10.0 — Moderately dated (2023-07-25, ~3.4 years ago).
- Editorial transparency: 2.0/10.0 — No explicit peer-review, fact-check, or editorial policy cues detected on the page (does not rule them out site-wide).

**Comparative Efficacy of Pharmacological Treatments for Acne Vulgaris: A Network Meta-Analysis of 221 Randomized Controlled Trials** (`62.0/100`)
- Author transparency: 0.0/20.0 — No named author or contributor metadata found.
- Publisher transparency: 18.0/20.0 — Explicit publisher metadata found: 'PubMed Central (PMC)' (pmc.ncbi.nlm.nih.gov).
- References and citations: 20.0/20.0 — 50 external reference links detected in the article body.
- Evidence quality: 20.0/20.0 — Based on substantial length (2595 words), frequent data/study references.
- Publication date and freshness: 2.0/10.0 — No publication or update date found in page metadata.
- Editorial transparency: 2.0/10.0 — No explicit peer-review, fact-check, or editorial policy cues detected on the page (does not rule them out site-wide).

**Checking your browser - reCAPTCHA** (`18.0/100`)
- Author transparency: 0.0/20.0 — No named author or contributor metadata found.
- Publisher transparency: 11.0/20.0 — Publisher fell back to domain name ('pubmed.ncbi.nlm.nih.gov') with no separate structured publisher metadata.
- References and citations: 0.0/20.0 — No external reference links detected in the main article body.
- Evidence quality: 3.0/20.0 — Based on brief content (18 words), few explicit data or study cues.
- Publication date and freshness: 2.0/10.0 — No publication or update date found in page metadata.
- Editorial transparency: 2.0/10.0 — No explicit peer-review, fact-check, or editorial policy cues detected on the page (does not rule them out site-wide).

## 10. Final Conclusion

The available evidence strongly supports oral isotretinoin as the most effective therapeutic option for acne vulgaris, particularly regarding its ability to induce prolonged remission in many patients. However, the evidence base has limitations: specific quantitative metrics for lesion reduction and precise regulatory definitions for severe nodular acne remain partially unverified or unsupported by the provided texts. Furthermore, the comparative efficacy of first-line topical treatments, such as tretinoin, could not be established due to insufficient evidence. Therefore, while isotretinoin appears superior in terms of overall efficacy and remission potential, clinical decisions should account for the lack of verified data on specific dosage outcomes and the unverified status of alternative first-line therapies.

## 11. Limitations

- Search snippets are never used as evidence; only accessible, non-paywalled public webpages were inspected.
- Uncalibrated LLM estimate reflecting evidence alignment, not a statistical probability.
- Unresolved or partially verified claims requiring follow-up: CLM-001, CLM-003, CLM-004.
- Independence caveats: CLM-002 (Some evidence has independence caveats (EVD-005).)
- 1 candidate page(s) could not be fetched or were skipped:
  - `https://www.sciencedirect.com/science/article/pii/S0190962288702029` — Skipped because robots.txt disallows automated access.

## 12. References

1. [Tretinoin vs Accutane (Isotretinoin): Head-to-Head Efficacy](https://healthrx.com/compare-skin-hair-aesthetics-rx/tretinoin-vs-isotretinoin--efficacy) (Author: HealthRX.com Editorial Team; Publisher: HealthRX.com; Date: 2026-06-12; Retrieved: 2026-12-30)
2. [Comparative Efficacy of Pharmacological Treatments for Acne Vulgaris: A Network Meta-Analysis of 221 Randomized Controlled Trials](https://pmc.ncbi.nlm.nih.gov/articles/PMC10365865/) (Publisher: PubMed Central (PMC); Retrieved: 2026-12-30)
3. [Accutane Before and After Results: What the Label and AAD Say | The Goal Is Clear](https://thegoalisclear.com/blog/accutane-before-and-after-results) (Author: https://thegoalisclear.com/about; Publisher: TheGoalIsClear; Date: 2026-06-25; Retrieved: 2026-12-30)
4. [Isotretinoin (Accutane): iPLEDGE and How Many Months | PFB](https://www.pharmafactbase.com/medicines/isotretinoin/) (Author: PharmaFactBase Fact Desk; Publisher: PharmaFactBase Fact Desk; Date: 2026-12-30; Retrieved: 2026-12-30)
5. [Checking your browser - reCAPTCHA](https://pubmed.ncbi.nlm.nih.gov/37487721/) (Publisher: pubmed.ncbi.nlm.nih.gov; Retrieved: 2026-12-30)
6. [Network Meta-analysis: Oral Isotretinoin Is the Most Effective Acne Treatment](https://practicaldermatology.com/news/network-meta-analysis-oral-isotretinoin-is-the-most-effective-acne-treatment/2461888/) (Author: PracticalDermatology Editorial Team; Publisher: PracticalDermatology; Date: 2023-07-25; Retrieved: 2026-12-30)
