"""Manually curated benchmark dataset of 25 research evaluation cases.

Important integrity note:
Reference claims and verification labels below represent manually specified
baseline expectations for testing and human review — NOT LLM self-judgments.
Run `python -m evaluation.test_cases` to inspect the benchmark and compute
reference metrics against sample runs.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from verification.verifier import VerificationStatus


class ReferenceClaim(BaseModel):
    """Manually authored reference claim used for offline benchmarking."""

    text: str
    expected_status: VerificationStatus
    notes: str = ""


class BenchmarkCase(BaseModel):
    """One manually defined research evaluation question."""

    case_id: str
    domain: str
    question: str
    reference_sources: list[str] = Field(default_factory=list)
    reference_claims: list[ReferenceClaim] = Field(default_factory=list)


BENCHMARK_CASES: list[BenchmarkCase] = [
    BenchmarkCase(
        case_id="BM-01",
        domain="AI & Healthcare",
        question="What are the evidence-backed applications and limitations of AI in medical imaging?",
        reference_sources=["who.int", "nih.gov", "fda.gov"],
        reference_claims=[
            ReferenceClaim(
                text="FDA has authorized AI/ML-enabled medical devices primarily in radiology.",
                expected_status="SUPPORTED",
            ),
            ReferenceClaim(
                text="AI imaging systems require validation across diverse clinical populations.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-02",
        domain="Climate Science",
        question="How does global solar photovoltaic cost change over the past decade?",
        reference_sources=["irena.org", "iea.org", "ourworldindata.org"],
        reference_claims=[
            ReferenceClaim(
                text="Utility-scale solar PV electricity costs declined sharply between 2010 and 2023.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-03",
        domain="Health & Exercise",
        question="Does regular aerobic exercise cure Type 1 diabetes?",
        reference_sources=["diabetes.org", "cdc.gov", "who.int"],
        reference_claims=[
            ReferenceClaim(
                text="Regular aerobic exercise cures Type 1 diabetes completely.",
                expected_status="CONTRADICTED",
                notes="Exercise aids fitness and insulin management but does not cure T1D.",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-04",
        domain="Software Engineering",
        question="What are the main benefits and drawbacks of automated unit testing?",
        reference_sources=["martinfowler.com", "testing.googleblog.com"],
        reference_claims=[
            ReferenceClaim(
                text="Automated unit tests help detect regressions early during code changes.",
                expected_status="SUPPORTED",
            ),
            ReferenceClaim(
                text="100% unit test coverage guarantees zero software bugs.",
                expected_status="CONTRADICTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-05",
        domain="Education",
        question="How effective is spaced repetition for long-term memory retention?",
        reference_sources=["nih.gov", "apa.org", "wikipedia.org"],
        reference_claims=[
            ReferenceClaim(
                text="Spaced repetition improves long-term recall compared with massed cramming.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-06",
        domain="Public Health",
        question="Do antibiotics treat viral infections such as the common cold?",
        reference_sources=["cdc.gov", "who.int", "nhs.uk"],
        reference_claims=[
            ReferenceClaim(
                text="Antibiotics effectively cure viral common cold infections.",
                expected_status="CONTRADICTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-07",
        domain="Cybersecurity",
        question="How effective is phishing-resistant multi-factor authentication at stopping account takeovers?",
        reference_sources=["cisa.gov", "nist.gov"],
        reference_claims=[
            ReferenceClaim(
                text="Phishing-resistant MFA significantly reduces account takeover risk compared to passwords alone.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-08",
        domain="Energy Storage",
        question="What are the trade-offs between LFP and NMC lithium-ion batteries in electric vehicles?",
        reference_sources=["iea.org", "energy.gov", "nrel.gov"],
        reference_claims=[
            ReferenceClaim(
                text="LFP batteries avoid cobalt and nickel cathodes used in NMC cells.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-09",
        domain="Nutrition",
        question="What is the relationship between dietary fiber intake and cardiovascular health?",
        reference_sources=["who.int", "heart.org", "hsph.harvard.edu"],
        reference_claims=[
            ReferenceClaim(
                text="Higher dietary fiber intake is associated with lower cardiovascular disease risk.",
                expected_status="SUPPORTED",
                notes="Note correlation vs causation wording carefully.",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-10",
        domain="Space Science",
        question="What are the primary scientific goals of the James Webb Space Telescope?",
        reference_sources=["nasa.gov", "esa.int"],
        reference_claims=[
            ReferenceClaim(
                text="JWST observes primarily in the infrared spectrum to study early galaxies and exoplanets.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-11",
        domain="Transportation",
        question="How do battery electric vehicles compare with gasoline cars in lifecycle greenhouse gas emissions?",
        reference_sources=["epa.gov", "iea.org", "theicct.org"],
        reference_claims=[
            ReferenceClaim(
                text="Battery electric vehicles generally produce lower lifecycle emissions than comparable gasoline vehicles.",
                expected_status="PARTIALLY_SUPPORTED",
                notes="Magnitude depends strongly on electricity grid mix and battery manufacturing.",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-12",
        domain="Economics",
        question="What are the major arguments for and against remote work productivity?",
        reference_sources=["nber.org", "stanford.edu", "oecd.org"],
        reference_claims=[
            ReferenceClaim(
                text="Remote work always increases productivity in every industry.",
                expected_status="CONTRADICTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-13",
        domain="Artificial Intelligence",
        question="What are the main causes and mitigations for hallucinations in large language models?",
        reference_sources=["nist.gov", "arxiv.org", "openai.com"],
        reference_claims=[
            ReferenceClaim(
                text="Retrieval-augmented generation reduces but does not eliminate LLM hallucinations.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-14",
        domain="Sleep Science",
        question="How does chronic sleep deprivation affect cognitive performance?",
        reference_sources=["cdc.gov", "nih.gov", "sleepfoundation.org"],
        reference_claims=[
            ReferenceClaim(
                text="Insufficient sleep impairs attention, working memory, and reaction time.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-15",
        domain="Agriculture",
        question="What are the benefits and limitations of vertical farming?",
        reference_sources=["fao.org", "usda.gov"],
        reference_claims=[
            ReferenceClaim(
                text="Vertical farms use substantially less water per unit of leafy green output than open fields.",
                expected_status="PARTIALLY_SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-16",
        domain="Physics",
        question="Has commercial nuclear fusion power generation reached net grid electricity delivery?",
        reference_sources=["iaea.org", "llnl.gov", "iter.org"],
        reference_claims=[
            ReferenceClaim(
                text="Commercial fusion reactors currently supply routine electricity to public power grids.",
                expected_status="CONTRADICTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-17",
        domain="Medicine",
        question="How does mRNA vaccine technology differ from traditional live-attenuated vaccines?",
        reference_sources=["cdc.gov", "who.int", "nih.gov"],
        reference_claims=[
            ReferenceClaim(
                text="mRNA vaccines deliver genetic instructions for making a target antigen rather than live weakened virus.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-18",
        domain="Web Standards",
        question="Why does HTTPS improve security over plain HTTP?",
        reference_sources=["mozilla.org", "ietf.org", "cloudflare.com"],
        reference_claims=[
            ReferenceClaim(
                text="HTTPS encrypts traffic in transit using TLS to protect confidentiality and integrity.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-19",
        domain="Environment",
        question="What fraction of global plastic waste is recycled?",
        reference_sources=["oecd.org", "unep.org"],
        reference_claims=[
            ReferenceClaim(
                text="Most global plastic waste ever produced has been recycled.",
                expected_status="CONTRADICTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-20",
        domain="Computer Science",
        question="What are the practical implications of quantum computing for RSA encryption?",
        reference_sources=["nist.gov", "cisa.gov"],
        reference_claims=[
            ReferenceClaim(
                text="Sufficiently large fault-tolerant quantum computers could break RSA using Shor's algorithm.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-21",
        domain="Water & Health",
        question="What are the documented benefits of handwashing with soap for disease prevention?",
        reference_sources=["cdc.gov", "who.int", "unicef.org"],
        reference_claims=[
            ReferenceClaim(
                text="Handwashing with soap reduces diarrheal and respiratory infection transmission.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-22",
        domain="AI Governance",
        question="What key principles are emphasized in the NIST AI Risk Management Framework?",
        reference_sources=["nist.gov"],
        reference_claims=[
            ReferenceClaim(
                text="NIST AI RMF organizes risk management around Govern, Map, Measure, and Manage functions.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-23",
        domain="Accessibility",
        question="Why are descriptive alt attributes important for web accessibility?",
        reference_sources=["w3.org", "mozilla.org"],
        reference_claims=[
            ReferenceClaim(
                text="Alternative text enables screen readers to convey image information to blind and low-vision users.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-24",
        domain="Materials Science",
        question="What are the current industrial scalability challenges of graphene production?",
        reference_sources=["nature.com", "nih.gov"],
        reference_claims=[
            ReferenceClaim(
                text="High-quality defect-free graphene remains challenging to manufacture cheaply at massive scale.",
                expected_status="PARTIALLY_SUPPORTED",
            ),
        ],
    ),
    BenchmarkCase(
        case_id="BM-25",
        domain="Urban Mobility",
        question="Do dedicated protected bike lanes increase cycling safety and ridership?",
        reference_sources=["nhtsa.gov", "dot.gov", "itdp.org"],
        reference_claims=[
            ReferenceClaim(
                text="Protected bicycle infrastructure is associated with lower cyclist injury rates in urban corridors.",
                expected_status="SUPPORTED",
            ),
        ],
    ),
]


def print_benchmark_summary() -> None:
    """Display a concise summary of the benchmark dataset."""
    domains = sorted({case.domain for case in BENCHMARK_CASES})
    total_claims = sum(len(case.reference_claims) for case in BENCHMARK_CASES)
    print(f"Benchmark cases: {len(BENCHMARK_CASES)}")
    print(f"Reference claims: {total_claims}")
    print(f"Domains covered ({len(domains)}): {', '.join(domains)}")


if __name__ == "__main__":
    print_benchmark_summary()
