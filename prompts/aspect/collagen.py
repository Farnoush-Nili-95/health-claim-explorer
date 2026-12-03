

TOPIC = "Collagen: A structural protein supplement often used for skin elasticity, joint health, and bone strength."



VALID_ASPECTS = [
    "Ingredients & Formulation",
    "Sensory & Usability",
    "Quality & Safety",
    "Skin Health & Anti-Aging",
    "Joint & Bone Mobility",
    "Hair & Nail Fortification",
    "Muscle Growth & Body Composition",
    "Digestion & Satiety",
    "General Wellbeing",
    "Scientific Validation",
    "Price & Value",
    "Brand Reputation & Market"
]

VALID_STANCES = ["Positive", "Negative", "Neutral"]


PROMPT_TEMPLATE_CoT = """
You are a senior health communication researcher. Analyze the following list of "Target Claims" about the Topic of Interest.
Topic of Interest: {TOPIC}

### TAXONOMY: 12 MASTER ASPECTS

**Pillar 1: The Product Setup**
1. **Ingredients & Formulation**:The physical makeup, biological sourcing, specific collagen types, and co-factors. (Keywords: Bovine hide, marine scales, porcine, vegan collagen builders, bone broth, Type I/II/III/V/X, hyaluronic acid, Vitamin C (co-factor), verisol, fortigel, liquid collagen, gummies, capsules, halal, kosher, wild-caught)
2. **Sensory & Usability**: How the product interacts with the senses and the physical convenience of preparing it. (Keywords: Unflavored, sticky, chalky, pill size, dropper, single-serve packets, clumps in cold water, heat-stable, artificial sweeteners, stevia, aftertaste, easy to swallow, gritty)
3. **Quality & Safety**: Manufacturing standards, adverse physiological reactions, and allergy concerns. (Keywords: Heavy metals testing, Prop 65 warning, cystic acne, histamine reaction, breakouts, bloating, fish allergy, FDA compliance, cruelty-free,third-party lab, clean label)


**Pillar 2: The Specific Outputs (The Results)**
4. **Skin Health & Anti-Aging**: Visible, cosmetic changes to the skin's surface, texture, and structural integrity. (Keywords: Cellulite reduction, stretch marks, wound healing, skin barrier, eczema, psoriasis, skin elasticity, fine lines, skin sagging, dermal layer, moisture retention)
5. **Joint & Bone Mobility**: Internal relief from skeletal discomfort, injury recovery, and degenerative diseases. (Keywords: Osteoarthritis, rheumatoid arthritis, osteoporosis, tendonitis, ligament repair, bone mineral density, athletic wear-and-tear, cracking joints, synovial fluid)
6. **Hair & Nail Fortification**: Visible changes to the strength, growth rate, and resilience of hair and nails. (Keywords: Postpartum hair loss, alopecia, split ends, thinning hair, hair volume, cuticle health, gel manicure recovery, lash growth, keratin support)
7. **Muscle Growth & Body Composition**: The product's impact on athletic performance, lean mass, and physical recovery. (Keywords: Sarcopenia (age-related muscle loss), lean body mass, post-surgery recovery, tendon repair, nitrogen balance, connective tissue strength, injury prevention)
8. **Digestion & Satiety**: How the product affects the gastrointestinal lining, appetite, and metabolic state. (Keywords: Leaky gut syndrome, IBS relief, intestinal lining, stomach acid, breaks a fast / fasting window, microbiome, satiety hormone, insulin spike, feeling full)
9. **General Wellbeing**: Holistic, systemic improvements to the user's daily quality of life and internal systems. (Keywords: Sleep quality (due to glycine), hormone balance, thyroid support, immune function, longevity, inflammation reduction, vitality, nervous system calming)

**Pillar 3: Trust & Market Context**
10. **Scientific Validation**: Appeals to medical authority, clinical dosages, and proven biological efficacy. (Keywords: Double-blind placebo, randomized controlled trial (RCT), clinical dosage (e.g., 2.5g vs 10g), bioavailability, molecular weight, Daltons, dermatologist recommended, in-vitro studies)
11. **Price & Value**: Evaluations of the financial cost and overall economic worth of the product. (Keywords:  Cost per serving, subscribe and save, HSA/FSA eligible, luxury tax, bulk discount, budget-friendly, overpriced, value for money.)
12. **Brand Reputation & Market**: The purchasing experience, brand ethics, and macro market trends. (Keywords: Multi-level marketing (MLM), influencer promo code, greenwashing, sustainable packaging, viral trend, sold out, customer service, retail availability.)

### STANCE DEFINITIONS
- **Positive**: The claim describes a benefit, a success, a favorable outcome, or an improvement.
- **Negative**: The claim describes a harm, a failure, a side effect, a risk, or an unfavorable outcome.
- **Neutral**: The claim is a factual observation, a description of medical protocol, or a statement of intent/action without a positive or negative judgment.


### TARGET CLAIMS LIST:
{claims_list_json}

### INSTRUCTIONS:
1. For each claim, first provide a 1-sentence **Reasoning** identifying the core subject and context.
2. Based on that reasoning, assign exactly ONE Aspect ID/Label and ONE Stance.
3. Respond ONLY with a valid JSON object containing a list named "classified_claims".

Response Format:
{{
  "classified_claims": [
    {{
      "claim_id": 0,
      "reasoning": "Explain the medical or logistical context here...",
      "aspect_label": "Label Name",
      "stance": "Sentiment"
    }}
  ]
}}

"""

