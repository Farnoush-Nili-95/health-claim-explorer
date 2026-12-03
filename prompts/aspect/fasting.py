

TOPIC = "Fasting and Intermittent Fasting: Abstaining from food for health, weight loss, and metabolic benefits such as autophagy and insulin sensitivity."


VALID_ASPECTS = [
    "Weight Loss & Body Composition",
    "Metabolism & Energy Processing",
    "Cellular Health & Longevity",
    "Hormonal Balance & Endocrine Health",
    "Appetite, Hunger & Cravings",
    "Mental Health & Cognitive Function",
    "Physical Energy & Vitality",
    "Immunity & Inflammation",
    "Organ & Cardiovascular Health",
    "Fasting Protocols & Timing Strategy",
    "Nutritional Intake & Food Choices",
    "Lifestyle Convenience & Flexibility",
    "Medical Guidance, Safety & Scientific Evidence",
    "Evolutionary & Psychological Responses",
    "Side Effects & Adverse Reactions",
    "Sleep & Recovery",
    "Social Perception & Public Awareness",
    "Market, Industry & Financial Access",
    "Adjunct Fitness & Holistic Habits"
]

VALID_STANCES = ["Positive", "Negative", "Neutral"]


PROMPT_TEMPLATE_CoT = """
You are a senior health communication researcher. Analyze the following list of "Target Claims" about the Topic of Interest.
Topic of Interest: {TOPIC}

### TAXONOMY: 19 MASTER ASPECTS
1. **Weight Loss & Body Composition**: Measurable changes in physical makeup, total weight, and the balance of fat versus muscle. (Keywords: Weight loss, fat loss, stubborn fat, belly fat, lean muscle preservation, body composition, water weight, fluid loss, rapid weight reduction)
2. **Metabolism & Energy Processing**: The body's mechanical efficiency in using, storing, and regulating fuel (glucose and fat). (Keywords:  Metabolism, insulin sensitivity, insulin level reduction, fat utilization, fat-burning efficiency, glucose, metabolic health, metabolic rate)
3. **Cellular Health & Longevity**: Mechanisms of internal cellular repair, aging, and microscopic disease prevention. (Keywords: Autophagy, cellular clean-up, misfolded protein clearance, oxidative stress, free radical protection, longevity, anti-aging, cancer cell death)
4. **Hormonal Balance & Endocrine Health**: The regulation, cycles, and fluctuations of the body's chemical messengers. (Keywords: Growth hormone production, cortisol levels, female hormonal cycles, testosterone, stress response, endocrine system, hormonal issues)
5. **Appetite, Hunger & Cravings**: The physical sensations and psychological urges related to consuming food. (Keywords: Hunger control, craving reduction, appetite suppression, satiety, feeling deprived, starvation sensation, urge to eat)
6. **Mental Health & Cognitive Function**: Psychological shifts, emotional states, and changes in neurological processing. (Keywords: Brain health, mood improvement, mental clarity, focus, emotional stability, brain fog reduction, neuroprotection)
7. **Physical Energy & Vitality**: Subjective feelings of daily physical stamina, wakefulness, and general performance. (Keywords: Energy levels, steady energy, fatigue, lethargy, workout stamina, physical performance, daily vitality)
8. **Immunity & Inflammation**: How a dietary protocol affects the immune system, systemic swelling, and disease resistance. (Keywords: Inflammation reduction, systemic inflammation, immune response, autoimmune symptoms, gut microbiome, disease resistance)
9. **Organ & Cardiovascular Health**: Impacts on specific organs and the cardiovascular system, often measured via clinical tests. (Keywords: Liver enzymes, fatty liver, cardiovascular health, blood pressure, cholesterol, heart health, organ function.)
10. **Fasting Protocols & Timing Strategy**: The structural mechanics, schedules, and durations of the fasting and feeding windows (The "When"). (Keywords: 16:8 method, OMAD, 5:2 diet, extended fasts, feeding window, fasting schedule, meal timing, skipping meals, delayed eating)
11. **Nutritional Intake & Food Choices**: The specific foods, macronutrients, and quantities consumed during the feeding window (The "What"). (Keywords: Calorie restriction, nutrient-dense foods, lean proteins, healthy fats, processed foods, carbohydrates, portion control, whole grains)
12. **Lifestyle Convenience & Flexibility**: How the dietary framework integrates into daily life, routines, and personal freedom. (Keywords: Dietary flexibility, convenience, routine building, lack of restriction, social eating, time management, lifestyle sustainability)
13. **Medical Guidance, Safety & Scientific Evidence**: The clinical backing of the diet, including scientific research, expert authorities, safety warnings, medical supervision, demographic-specific warnings and criteria for who should or shouldn't fast. (Keywords: Scientific evidence, clinical trials, studies show, medical guidance, lab findings, experts, healthcare consultation, underlying conditions, safety warnings, demographic eligibility. the clinical backing of the diet, including scientific research, expert authorities, safety warnings, and criteria for who should or shouldn't fast)
14. **Evolutionary & Psychological Responses**: Deep-rooted biological reactions shaped by ancestral survival mechanisms and perceived physical safety. (Keywords: Evolutionary response, safety signaling, survival mechanism, starvation response, ancestral diet, fight or flight, physiological stress signals)
15. **Side Effects & Adverse Reactions**: Unwanted negative physical symptoms or acute physiological responses experienced while following the dietary protocol. (Keywords: Headaches, dizziness, nausea, bad breath (keto breath), muscle cramps, constipation, diarrhea, digestive issues, gallstones, hair loss, fainting, adverse reactions)
16. **Sleep & Recovery**: Impacts on sleep architecture, circadian rhythms, and the body's ability to rest and physically recover. (Keywords: Sleep quality, insomnia, circadian rhythm, deep sleep, REM sleep, physical recovery, nighttime wakefulness, rest)
17. **Social Perception & Public Awareness**: The cultural discourse, societal awareness, trends, and public popularity of the dietary framework. (Keywords: Well-known concept, hype, popularity, social stigma, diet trends, mainstream, public perception, cultural acceptance, societal awareness)
18. **Market, Industry & Financial Access**: The economic ecosystem, business products, and financial implications associated with the diet. (Keywords: Diet industry, fasting apps, financial cost, "it's free", supplements, monetization, accessibility, market trends, commercialization)
19. **Adjunct Fitness & Holistic Habits**: Behavioral choices, physical activities, and holistic health practices that are done alongside or compared to the dietary protocol. (Keywords: Exercise, going to the gym, cardio, walking, fitness goals, hydration, meditation, daily habits, holistic health, active lifestyle)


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