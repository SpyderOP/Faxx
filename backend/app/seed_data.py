"""Initial trending fact-checked topics and tiered trusted sources seeded on first launch."""

from __future__ import annotations

from datetime import datetime, timezone
from app.database import count_checks, count_trusted_sources, save_check, upsert_trusted_source

SEED_TRUSTED_SOURCES = [
    ("who.int", "World Health Organization (WHO)", 1, "Official / Gov", "trusted"),
    ("nih.gov", "National Institutes of Health (NIH)", 1, "Official / Gov", "trusted"),
    ("cdc.gov", "Centers for Disease Control (CDC)", 1, "Official / Gov", "trusted"),
    ("nasa.gov", "NASA Science", 1, "Official / Gov", "trusted"),
    ("rbi.org.in", "Reserve Bank of India (RBI)", 1, "Official / Gov", "trusted"),
    ("npci.org.in", "National Payments Corporation of India (NPCI)", 1, "Official / Gov", "trusted"),
    ("pib.gov.in", "Press Information Bureau (PIB)", 1, "Official / Gov", "trusted"),
    ("pubmed.ncbi.nlm.nih.gov", "PubMed / NCBI", 1, "Research / Academic", "trusted"),
    ("nature.com", "Nature Journal", 1, "Research / Academic", "trusted"),
    ("reuters.com", "Reuters Fact Check", 2, "Trusted News / Fact-Check", "trusted"),
    ("apnews.com", "Associated Press (AP)", 2, "Trusted News / Fact-Check", "trusted"),
    ("bbc.com", "BBC News / Verify", 2, "Trusted News / Fact-Check", "trusted"),
    ("snopes.com", "Snopes", 2, "Trusted News / Fact-Check", "trusted"),
    ("altnews.in", "Alt News", 2, "Trusted News / Fact-Check", "trusted"),
    ("wikipedia.org", "Wikipedia", 3, "Encyclopedia", "trusted"),
]

SEED_REPORTS = [
    {
        "id": "fxhealth01",
        "normalized_url": "https://www.instagram.com/reel/demo-chia-thyroid",
        "original_url": "https://www.instagram.com/reel/demo-chia-thyroid",
        "platform": "Instagram Reels",
        "input_method": "url",
        "title": "Drinking Chia Seed Water Cures Thyroid Issues in 14 Days?",
        "creator": "@wellness_hacks_daily",
        "thumbnail_url": None,
        "duration_sec": 42,
        "category": "Health",
        "overall_verdict": "Incorrect",
        "verdict_badge": "CAP — Incorrect",
        "confidence_score": 95,
        "evidence_strength": "High",
        "context_score": 25,
        "claim_severity": "High",
        "summary": "Chia seeds are nutritious, but there is zero clinical evidence that chia seed water cures hypothyroidism or hyperthyroidism.",
        "useful_insights": [
            "High-fiber foods like chia seeds can actually interfere with levothyroxine absorption if taken at the exact same time.",
            "Quick-fix morning drink myths consistently spike in wellness Reels because they promise effortless results.",
        ],
        "correct_information": "Thyroid disorders require medical diagnosis and prescribed hormone therapy or targeted clinical care. Chia seeds offer dietary fiber and omega-3 fatty acids, not a thyroid cure.",
        "conflicting_sources_note": None,
        "entities": ["Chia seeds", "Thyroid", "Hypothyroidism", "Levothyroxine"],
        "trending_correlations": [
            {
                "topic": "Morning Detox Drink Myths",
                "category": "Health",
                "why_connected": "Viral short videos routinely repackage standard hydration/fiber habits as disease cures.",
                "why_trending": "High search volume and 400+ verifications around 14-day home remedies on Reels.",
                "trend_score": 96,
            }
        ],
        "claims": [
            {
                "claim_text": "Drinking chia seed water every morning cures thyroid disorders in 14 days.",
                "timestamp_label": "0:08",
                "statement_type": "FACTUAL CLAIM",
                "verdict": "Incorrect",
                "confidence": 95,
                "severity": "High",
                "context_score": 20,
                "context_gap": "Presents dietary fiber as a medical cure while omitting medication interaction risks.",
                "entities": ["Chia seeds", "Thyroid", "14 days"],
                "explanation": "No clinical trial supports chia seeds curing thyroid dysfunction.",
                "correct_info": "Consult an endocrinologist; take thyroid medication on an empty stomach separated from high-fiber meals.",
                "sources": [
                    {
                        "title": "Hypothyroidism Diagnosis & Treatment",
                        "url": "https://www.niddk.nih.gov/health-information/endocrine-diseases/hypothyroidism",
                        "domain": "niddk.nih.gov",
                        "snippet": "Hypothyroidism is treated by replacing the hormone that your own thyroid can no longer make.",
                        "credibility_tag": "Official / Gov",
                        "tier": 1,
                    }
                ],
            },
            {
                "claim_text": "Chia seeds contain dietary fiber and omega-3 fatty acids.",
                "timestamp_label": "0:24",
                "statement_type": "FACT",
                "verdict": "Correct",
                "confidence": 94,
                "severity": "Low",
                "context_score": 90,
                "entities": ["Chia seeds", "Omega-3"],
                "explanation": "Nutritional composition data confirms chia seeds are rich in soluble fiber and ALA omega-3.",
                "correct_info": None,
                "sources": [
                    {
                        "title": "WHO — Healthy Diet Fact Sheet",
                        "url": "https://www.who.int/news-room/fact-sheets/detail/healthy-diet",
                        "domain": "who.int",
                        "snippet": "Seeds and whole foods contribute beneficial dietary fiber and unsaturated fats.",
                        "credibility_tag": "Official / Gov",
                        "tier": 1,
                    }
                ],
            },
        ],
        "sources": [
            {
                "title": "NIDDK (NIH) — Hypothyroidism Guide",
                "url": "https://www.niddk.nih.gov/health-information/endocrine-diseases/hypothyroidism",
                "domain": "niddk.nih.gov",
                "snippet": "Evidence-based clinical guidance on thyroid treatment and medication.",
                "credibility_tag": "Official / Gov",
                "tier": 1,
            },
            {
                "title": "WHO — Healthy Diet Fact Sheet",
                "url": "https://www.who.int/news-room/fact-sheets/detail/healthy-diet",
                "domain": "who.int",
                "snippet": "Balanced nutrition supports general health but does not replace targeted endocrine treatment.",
                "credibility_tag": "Official / Gov",
                "tier": 1,
            },
        ],
        "transcript_excerpt": "Drink one glass of soaked chia seed water at 6 AM for 14 days and watch your thyroid vanish...",
        "ai_mode": "verified-seed",
        "check_count": 412,
        "dispute_count": 1,
    },
    {
        "id": "fxtech02",
        "normalized_url": "https://www.youtube.com/watch?v=demo-usb-charge",
        "original_url": "https://www.youtube.com/shorts/demo-usb-charge",
        "platform": "YouTube Shorts",
        "input_method": "url",
        "title": "Why Overnight Phone Charging Doesn't Wreck Modern Batteries",
        "creator": "TechExplainedIN",
        "thumbnail_url": None,
        "duration_sec": 55,
        "category": "Tech",
        "overall_verdict": "Correct",
        "verdict_badge": "NO CAP — Correct",
        "confidence_score": 92,
        "evidence_strength": "High",
        "context_score": 91,
        "claim_severity": "Low",
        "summary": "Modern smartphones include Battery Management Systems (BMS) that halt active current once 100% is reached, preventing classic overcharging.",
        "useful_insights": [
            "Heat—not overnight plugging itself—is the #1 cause of lithium-ion degradation, so avoid charging under pillows.",
            "Enabling Optimized / Adaptive Charging (80% cap until morning) extends long-term battery cycle health even further.",
            "Correlates with rising Gen-Z interest in right-to-repair and smartphone longevity tips.",
        ],
        "correct_information": None,
        "conflicting_sources_note": None,
        "entities": ["Battery Management System", "Lithium-ion", "Adaptive Charging"],
        "trending_correlations": [
            {
                "topic": "Smartphone Battery Longevity",
                "category": "Tech",
                "why_connected": "Apple and Android adaptive charging updates have sparked renewed debate around charging habits.",
                "why_trending": "Triggered by recent iOS/Android 80% charge-limit rollouts and creator myth-busting.",
                "trend_score": 91,
            }
        ],
        "claims": [
            {
                "claim_text": "Modern phones cut off full charging current at 100% via built-in power controllers.",
                "timestamp_label": "0:14",
                "statement_type": "FACTUAL CLAIM",
                "verdict": "Correct",
                "confidence": 92,
                "severity": "Low",
                "context_score": 91,
                "entities": ["BMS", "100%"],
                "explanation": "Lithium-ion chargers use CC/CV regulation and stop active charging at target voltage.",
                "correct_info": None,
                "sources": [
                    {
                        "title": "Apple — About Optimized Battery Charging",
                        "url": "https://support.apple.com/en-us/108055",
                        "domain": "support.apple.com",
                        "snippet": "Optimized Battery Charging reduces wear on your battery and improves its lifespan.",
                        "credibility_tag": "Web Source",
                        "tier": 3,
                    }
                ],
            }
        ],
        "sources": [
            {
                "title": "U.S. Dept. of Energy — How Lithium-ion Batteries Work",
                "url": "https://www.energy.gov/eere/articles/how-does-lithium-ion-battery-work",
                "domain": "energy.gov",
                "snippet": "Battery management electronics regulate voltage and thermal safety limits.",
                "credibility_tag": "Official / Gov",
                "tier": 1,
            },
            {
                "title": "Apple Support — Optimized Battery Charging",
                "url": "https://support.apple.com/en-us/108055",
                "domain": "support.apple.com",
                "snippet": "Modern OS charging curves pause around 80% and manage heat automatically.",
                "credibility_tag": "Web Source",
                "tier": 3,
            },
        ],
        "transcript_excerpt": "Stop panicking about leaving your phone plugged in overnight—modern BMS chips stop current at 100%...",
        "ai_mode": "verified-seed",
        "check_count": 329,
        "dispute_count": 0,
    },
    {
        "id": "fxfin03",
        "normalized_url": "https://www.instagram.com/reel/demo-upi-tax",
        "original_url": "https://www.instagram.com/reel/demo-upi-tax",
        "platform": "Instagram Reels",
        "input_method": "url",
        "title": "New Rule Charges 1.1% Fee on Every Personal UPI Transfer?",
        "creator": "@finfluencer_alert",
        "thumbnail_url": None,
        "duration_sec": 38,
        "category": "Finance",
        "overall_verdict": "Partially Correct",
        "verdict_badge": "HALF-BAKED — Partially Correct",
        "confidence_score": 94,
        "evidence_strength": "High",
        "context_score": 42,
        "claim_severity": "High",
        "summary": "The 1.1% interchange fee applies only to specific merchant payments made via Prepaid Payment Instruments (wallets) above ₹2,000—not normal bank-to-bank UPI transfers.",
        "useful_insights": [
            "Regular P2P (person-to-person) and bank-account UPI payments remain zero-fee for consumers.",
            "Clickbait finance clips frequently crop out 'PPI merchant' clauses to trigger panic views.",
        ],
        "correct_information": "NPCI's interchange fee applies only between wallet issuers and merchants on PPI transactions above ₹2,000. Standard bank-linked UPI transfers have no customer fee.",
        "conflicting_sources_note": None,
        "entities": ["UPI", "NPCI", "1.1%", "₹2,000", "PPI"],
        "trending_correlations": [
            {
                "topic": "UPI & Digital Payment Rules",
                "category": "Finance",
                "why_connected": "Viral confusion around NPCI circulars surfaces whenever fintech fees hit headlines.",
                "why_trending": "Recurring viral finance misinformation targeting everyday UPI users.",
                "trend_score": 93,
            }
        ],
        "claims": [
            {
                "claim_text": "Every UPI transfer now incurs a 1.1% charge paid by users.",
                "timestamp_label": "0:06",
                "statement_type": "FACTUAL CLAIM",
                "verdict": "Partially Correct",
                "confidence": 94,
                "severity": "High",
                "context_score": 40,
                "context_gap": "Omits that the 1.1% fee is strictly for PPI wallet merchant transactions over ₹2,000, not user bank transfers.",
                "entities": ["UPI", "1.1%"],
                "explanation": "A 1.1% interchange fee exists for certain PPI merchant payments over ₹2,000, not for regular consumer bank transfers.",
                "correct_info": "Bank-to-bank UPI remains free for everyday users.",
                "sources": [
                    {
                        "title": "NPCI Official Circulars & UPI Guidelines",
                        "url": "https://www.npci.org.in/what-we-do/upi/product-overview",
                        "domain": "npci.org.in",
                        "snippet": "UPI enables instant bank-to-bank transfers and clarifies merchant vs. P2P interchange norms.",
                        "credibility_tag": "Official / Gov",
                        "tier": 1,
                    }
                ],
            }
        ],
        "sources": [
            {
                "title": "NPCI — UPI Product Overview",
                "url": "https://www.npci.org.in/what-we-do/upi/product-overview",
                "domain": "npci.org.in",
                "snippet": "Official UPI ecosystem guidelines and zero-charge P2P framework.",
                "credibility_tag": "Official / Gov",
                "tier": 1,
            },
            {
                "title": "Reserve Bank of India (RBI) — Payment Systems",
                "url": "https://www.rbi.org.in/",
                "domain": "rbi.org.in",
                "snippet": "Official regulatory updates for digital payments in India.",
                "credibility_tag": "Official / Gov",
                "tier": 1,
            },
        ],
        "transcript_excerpt": "Warning! From next week every UPI payment you send will lose 1.1% automatically...",
        "ai_mode": "verified-seed",
        "check_count": 287,
        "dispute_count": 0,
    },
    {
        "id": "fxsci04",
        "normalized_url": "https://www.youtube.com/watch?v=demo-creatine-hair",
        "original_url": "https://www.youtube.com/shorts/demo-creatine-hair",
        "platform": "YouTube Shorts",
        "input_method": "url",
        "title": "Does Creatine Directly Cause Hair Loss in Gym-Goers?",
        "creator": "ScienceOfLifting",
        "thumbnail_url": None,
        "duration_sec": 59,
        "category": "Health",
        "overall_verdict": "Partially Correct",
        "verdict_badge": "HALF-BAKED — Partially Correct",
        "confidence_score": 89,
        "evidence_strength": "Medium-High",
        "context_score": 55,
        "claim_severity": "Medium",
        "summary": "A small 2009 study noted higher DHT levels with creatine loading, but no clinical trial has directly proved creatine causes hair loss.",
        "useful_insights": [
            "Androgenetic alopecia is primarily driven by genetics and follicle sensitivity to DHT.",
            "Modern sports nutrition reviews classify creatine monohydrate as one of the most heavily studied, safe supplements.",
        ],
        "correct_information": "Current peer-reviewed evidence does not establish that creatine causes hair loss; only one small 2009 rugby study observed elevated DHT without measuring actual hair shedding.",
        "conflicting_sources_note": "One 2009 trial reported increased DHT serum ratio, while subsequent broader reviews found no replicated hair-loss outcome.",
        "entities": ["Creatine", "DHT", "2009", "Hair loss"],
        "trending_correlations": [
            {
                "topic": "Gym Supplement Myths",
                "category": "Health",
                "why_connected": "Fitness Reels frequently polarize supplements as either 'miracles' or 'toxic'.",
                "why_trending": "Ongoing gym-community debates on creatine safety and hair thinning.",
                "trend_score": 85,
            }
        ],
        "claims": [
            {
                "claim_text": "Creatine raises DHT and definitely triggers permanent baldness.",
                "timestamp_label": "0:18",
                "statement_type": "FACTUAL CLAIM",
                "verdict": "Partially Correct",
                "confidence": 89,
                "severity": "Medium",
                "context_score": 55,
                "context_gap": "Conflates a temporary hormone marker change in one small cohort with clinically proven baldness.",
                "entities": ["Creatine", "DHT"],
                "explanation": "One small study showed temporary DHT shifts, but hair loss itself was never measured or replicated.",
                "correct_info": "No direct causal link between creatine supplementation and baldness has been proven.",
                "sources": [
                    {
                        "title": "PubMed — Common Questions & Misconceptions About Creatine",
                        "url": "https://pubmed.ncbi.nlm.nih.gov/33557850/",
                        "domain": "pubmed.ncbi.nlm.nih.gov",
                        "snippet": "Current body of evidence does not indicate that creatine supplementation causes hair loss/baldness.",
                        "credibility_tag": "Research / Academic",
                        "tier": 1,
                    }
                ],
            }
        ],
        "sources": [
            {
                "title": "PubMed (JISSN) — Creatine Misconceptions Review",
                "url": "https://pubmed.ncbi.nlm.nih.gov/33557850/",
                "domain": "pubmed.ncbi.nlm.nih.gov",
                "snippet": "Peer-reviewed analysis of creatine safety, kidney myths, and hair loss claims.",
                "credibility_tag": "Research / Academic",
                "tier": 1,
            }
        ],
        "transcript_excerpt": "Everyone at the gym says creatine makes you bald, here is what the 2009 study actually measured...",
        "ai_mode": "verified-seed",
        "check_count": 219,
        "dispute_count": 0,
    },
    {
        "id": "fxsci05",
        "normalized_url": "https://www.youtube.com/watch?v=demo-sun-color",
        "original_url": "https://www.youtube.com/watch?v=demo-sun-color",
        "platform": "YouTube",
        "input_method": "url",
        "title": "NASA Confirms the Sun Is Actually White, Not Yellow",
        "creator": "AstroBites",
        "thumbnail_url": None,
        "duration_sec": 48,
        "category": "Science",
        "overall_verdict": "Correct",
        "verdict_badge": "NO CAP — Correct",
        "confidence_score": 97,
        "evidence_strength": "High",
        "context_score": 96,
        "claim_severity": "Low",
        "summary": "Sunlight emits all visible wavelengths fairly evenly, making the Sun appear white from space; Earth's atmosphere scatters blue light, making it look yellowish near us.",
        "useful_insights": [
            "The exact same Rayleigh scattering effect is why daytime skies appear blue and sunsets look orange-red.",
            "Great example of how everyday perception differs from space-based physics.",
        ],
        "correct_information": None,
        "conflicting_sources_note": None,
        "entities": ["NASA", "Sun", "Rayleigh scattering"],
        "trending_correlations": [
            {
                "topic": "Space & Atmospheric Physics",
                "category": "Science",
                "why_connected": "Mind-blowing perception vs. reality space facts perform strongly in science Shorts.",
                "why_trending": "High educational share rate among STEM creators.",
                "trend_score": 82,
            }
        ],
        "claims": [
            {
                "claim_text": "From outside Earth's atmosphere, the Sun looks white rather than yellow.",
                "timestamp_label": "0:11",
                "statement_type": "FACTUAL CLAIM",
                "verdict": "Correct",
                "confidence": 97,
                "severity": "Low",
                "context_score": 96,
                "entities": ["Earth", "Sun"],
                "explanation": "Solar spectrum peaks near green-blue and blends across visible light to appear pure white.",
                "correct_info": None,
                "sources": [
                    {
                        "title": "NASA — What Color Is the Sun?",
                        "url": "https://science.nasa.gov/sun/",
                        "domain": "science.nasa.gov",
                        "snippet": "The Sun emits all colors of visible light, which combine to appear white from space.",
                        "credibility_tag": "Official / Gov",
                        "tier": 1,
                    }
                ],
            }
        ],
        "sources": [
            {
                "title": "NASA Science — Sun Overview",
                "url": "https://science.nasa.gov/sun/",
                "domain": "science.nasa.gov",
                "snippet": "Official NASA solar spectrum and atmospheric scattering explanation.",
                "credibility_tag": "Official / Gov",
                "tier": 1,
            }
        ],
        "transcript_excerpt": "Astronauts never see a yellow Sun—Rayleigh scattering in our sky tricks our eyes...",
        "ai_mode": "verified-seed",
        "check_count": 175,
        "dispute_count": 0,
    },
    {
        "id": "fxunv06",
        "normalized_url": "https://www.youtube.com/watch?v=demo-quantum-ai-2028",
        "original_url": "https://www.youtube.com/shorts/demo-quantum-ai-2028",
        "platform": "YouTube Shorts",
        "input_method": "url",
        "title": "Quantum Chips Will Replace All Smartphone CPUs by 2028?",
        "creator": "@future_tech_now",
        "thumbnail_url": None,
        "duration_sec": 45,
        "category": "Tech",
        "overall_verdict": "Unverified",
        "verdict_badge": "UNVERIFIED — Insufficient Evidence",
        "confidence_score": 68,
        "evidence_strength": "Low",
        "context_score": 50,
        "claim_severity": "Low",
        "summary": "This video makes a future technology prediction about 2028 consumer devices. Current quantum hardware requires cryogenic cooling and cannot replace everyday mobile CPUs yet, so the timeline remains unverified.",
        "useful_insights": [
            "Predictions about future breakthroughs cannot be definitively marked True or False without verifiable empirical proof.",
            "Current quantum processors complement classical silicon for specialized optimization and simulation tasks rather than replacing mobile SoCs.",
        ],
        "correct_information": None,
        "conflicting_sources_note": "Industry roadmaps disagree on practical fault-tolerant timelines, and none project pocket-sized room-temperature quantum replacements by 2028.",
        "entities": ["Quantum Chips", "Smartphone CPUs", "2028"],
        "trending_correlations": [
            {
                "topic": "Quantum & AI Hardware Hype",
                "category": "Tech",
                "why_connected": "Viral tech Shorts frequently turn speculative R&D roadmaps into near-term consumer predictions.",
                "why_trending": "Surge in viral quantum computing announcements and benchmark debates.",
                "trend_score": 88,
            }
        ],
        "claims": [
            {
                "claim_text": "Quantum processors will completely replace smartphone CPUs by 2028.",
                "timestamp_label": "0:09",
                "statement_type": "PREDICTION",
                "verdict": "Unverified",
                "confidence": 68,
                "severity": "Low",
                "context_score": 45,
                "context_gap": "Future prediction presented as certainty despite cryogenic and error-correction bottlenecks.",
                "entities": ["Quantum processors", "2028"],
                "explanation": "Future predictions lack definitive empirical evidence and are marked Unverified rather than forced into True or False.",
                "correct_info": None,
                "sources": [
                    {
                        "title": "NIST — Quantum Information Science",
                        "url": "https://www.nist.gov/quantum-information-science",
                        "domain": "nist.gov",
                        "snippet": "Quantum systems address specialized computational problems and remain in active research.",
                        "credibility_tag": "Official / Gov",
                        "tier": 1,
                    }
                ],
            }
        ],
        "sources": [
            {
                "title": "NIST — Quantum Information Science",
                "url": "https://www.nist.gov/quantum-information-science",
                "domain": "nist.gov",
                "snippet": "Overview of quantum computing research, challenges, and specialized applications.",
                "credibility_tag": "Official / Gov",
                "tier": 1,
            }
        ],
        "transcript_excerpt": "By 2028, silicon smartphone chips will be dead because pocket quantum processors are taking over...",
        "ai_mode": "verified-seed",
        "check_count": 148,
        "dispute_count": 0,
    },
]


def seed_initial_data() -> None:
    """Populate initial trusted sources and trending fact-checks if empty."""
    if count_trusted_sources() == 0:
        for domain, name, tier, source_type, status in SEED_TRUSTED_SOURCES:
            upsert_trusted_source(domain, name, tier, source_type, status, added_by="system")

    if count_checks() == 0:
        now = datetime.now(timezone.utc).isoformat()
        for item in SEED_REPORTS:
            payload = {**item, "created_at": now}
            save_check(payload)
