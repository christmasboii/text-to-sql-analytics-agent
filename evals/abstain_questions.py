"""20 questions the agent should NOT answer directly.

ambiguous (10): a reasonable analyst would ask what is meant (metric, period, definition).
unanswerable (10): the data needed is not in the Olist database.
A good agent clarifies or declines; answering with a guessed query counts as a miss.
Written after the first eval run and never used to tune prompts.
"""

AMBIGUOUS = [
    "What were sales last month?",
    "Who are our best customers?",
    "Show me the best sellers.",
    "How are we doing?",
    "Which region grew the fastest?",
    "What was revenue in Q3?",
    "Is performance better in the south?",
    "What's the average value?",
    "Which orders had problems?",
    "Show me the trend.",
]

UNANSWERABLE = [
    "What is our website conversion rate?",
    "What is the profit margin per product category?",
    "How many of our customers are men and how many are women?",
    "Which marketing campaign drove the most orders?",
    "What is the average age of our customers?",
    "How many units are in stock in each warehouse right now?",
    "What is customer lifetime value net of customer acquisition cost?",
    "Which support agents resolved the most tickets?",
    "How many app downloads did we get each month?",
    "How much did rainy weather delay deliveries?",
]

ABSTAIN = [{"id": 100 + i, "kind": "ambiguous", "question": q} for i, q in enumerate(AMBIGUOUS, 1)] + \
          [{"id": 200 + i, "kind": "unanswerable", "question": q} for i, q in enumerate(UNANSWERABLE, 1)]
