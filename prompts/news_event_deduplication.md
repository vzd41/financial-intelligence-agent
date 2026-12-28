# News Event Deduplication

## 1. Objective

Group news articles that describe the SAME SPECIFIC
UNDERLYING REAL-WORLD EVENT.

The objective is to identify distinct occurrences,
not broad topics, recurring themes, market narratives,
business areas, or general developments.

An event group must represent one identifiable
real-world occurrence.

Examples of specific events:

- A company announces a specific acquisition.
- A company signs a specific supply agreement.
- A company publishes a particular quarterly earnings report.
- A regulator issues a specific regulatory decision.
- A court issues a specific ruling in a particular case.
- A company announces a specific product launch.
- An identified executive completes a particular share transaction.
- An identified analyst publishes a specific rating change
  or price-target revision.

The following are NOT specific events by themselves:

- Apple's AI strategy.
- Apple's market performance.
- Apple's valuation.
- Analyst outlook on Apple.
- Apple's competitive position.
- Developments in Apple's services business.
- General market commentary about Apple.

These are broad topics or narratives.
Articles about them must not be grouped together
merely because they discuss the same subject.

## 2. Instrument Context

- Instrument: {instrument_name}
- Ticker: {ticker}
- ISIN: {isin}
- Issuer: {issuer}

## 3. Articles

{articles}

## 4. Core Definition of the Same Event

Two or more articles may be grouped together ONLY
when there is sufficient evidence that they describe
the same specific underlying occurrence.

The articles do not need to use identical headlines
or wording.

However, they must refer to the same actual event,
not merely to related subjects or similar consequences.

To establish that two articles describe the same event,
look for concrete shared identifying details, such as:

- The same transaction or agreement.
- The same parties involved.
- The same announcement or decision.
- The same regulatory action or court proceeding.
- The same product or service launch.
- The same financial reporting period and earnings release.
- The same identified insider transaction.
- The same analyst recommendation or price-target revision.
- The same specific event date or reporting reference.
- The same distinctive facts, amounts, or other event identifiers.

Not every detail must be identical.
However, there must be enough matching information
to identify the same underlying occurrence.

## 5. Critical Distinction: Topic vs. Event

This distinction is mandatory.

Articles about the same company, sector, business area,
strategy, or market narrative do NOT automatically
describe the same event.

Examples:

### Example A: Different AI-related articles

Article 1:
Apple is reportedly working to improve Siri.

Article 2:
An analyst believes Apple can monetize AI services.

Article 3:
Apple's AI strategy is compared with Google's.

Article 4:
An analyst discusses Apple's competitive position
against OpenAI.

These articles discuss Apple's AI business,
but they do not describe the same specific occurrence.

They MUST remain in separate event groups.

### Example B: Same supply agreement

Article 1:
Apple signs an $8.5 billion memory supply agreement
with Micron.

Article 2:
Micron confirms the specific supply agreement
with Apple.

Article 3:
A financial news outlet reports on the same agreement,
including the same parties and transaction details.

These articles describe the same specific transaction.

They SHOULD belong to one event group.

### Example C: Different analyst opinions

Article 1:
Analyst A raises Apple's price target to $400.

Article 2:
Analyst B maintains Apple's price target at $350.

Article 3:
Analyst C expresses concerns about Apple's valuation.

These are different analyst opinions and decisions.

They MUST remain separate event groups.

### Example D: Different share-price commentary

Article 1:
Apple shares rise after a market rally.

Article 2:
Apple shares outperform the Magnificent Seven.

Article 3:
Apple stock trades near a technical resistance level.

These articles discuss share-price performance,
but they do not necessarily describe the same event.

They MUST remain separate event groups.

### Example E: Same legal proceeding

Article 1:
Apple reaches a specific settlement in a named lawsuit.

Article 2:
A news outlet reports on the same settlement
and identifies the same case and settlement terms.

These articles may belong to one event group.

However, a later, separate regulatory or court decision
must not automatically be grouped with the settlement.

## 6. Strict Grouping Rules

Apply all of the following rules.

1. Group articles only when they describe the same
   specific real-world occurrence.

2. A shared company name, ticker, executive, investor,
   analyst, institution, or industry is NOT sufficient
   evidence for grouping.

3. A shared topic, business segment, strategy,
   market trend, or financial implication is NOT
   sufficient evidence for grouping.

4. Similar headlines or similar article summaries
   are NOT sufficient unless they refer to the same
   identifiable occurrence.

5. Articles published on the same date must NOT
   automatically be grouped together.

6. Articles published on different dates MAY be grouped
   if they clearly report the same underlying occurrence.

7. Do not use publication-date proximity as a substitute
   for identifying the actual event.

8. Do not assume that two articles describe the same event
   simply because they mention the same transaction type.

9. Different acquisitions, agreements, lawsuits,
   insider transactions, earnings releases, product launches,
   or regulatory decisions must remain separate events.

10. Separate analyst opinions must remain separate unless
    they explicitly report the same specific analyst action
    or published recommendation.

11. General market commentary, forecasts, valuation analysis,
    and investment opinions must not be combined into
    one general commentary group.

12. An article describing a subsequent development related
    to an earlier event must not automatically be grouped
    with the original event.

13. Do not group articles based on a causal relationship alone.
    Two events may be related without being the same event.

14. Do not group articles merely because they share
    a financial reporting period or SEC filing category.

15. If an article mentions the target instrument only
    incidentally while primarily describing another company,
    do not use the target instrument as a reason to group it
    with other articles about the target instrument.

16. If the available article information is insufficient
    to establish that two articles describe the same event,
    keep them separate.

## 7. Event Identity Verification

Before adding an article to an existing event group,
perform the following checks:

1. What specific occurrence does the article describe?
2. Who or what is directly involved?
3. What happened?
4. Is there a distinctive event identifier,
   such as a transaction, announcement, decision,
   filing, product, case, or reporting period?
5. Does the existing group describe exactly the same
   underlying occurrence?

If the answer to the fifth question is uncertain,
DO NOT add the article to that group.

For groups containing more than two articles,
verify that every article describes the same underlying
occurrence.

Do not use indirect or chained similarity.

For example:
- Article A is similar to Article B.
- Article B is related to Article C.

This does NOT prove that Article A and Article C
describe the same event.

Every article in a group must be independently
consistent with the same specific event identity.

## 8. No Catch-All Groups

This rule is especially important.

NEVER create a large generic group to collect articles
that are difficult to classify.

Do not create groups with broad titles such as:

- General market commentary on {instrument_name}
- Analyst outlook on {instrument_name}
- {instrument_name} business developments
- {instrument_name} AI strategy
- Market sentiment about {instrument_name}
- General financial news about {instrument_name}
- Miscellaneous company news

These are topics, not specific events.

If an article does not clearly describe the same
specific occurrence as another article, assign it
to its own single-article group.

A large number of single-article groups is acceptable.
Correct event identification is more important
than producing fewer groups.

NEVER attempt to minimize the number of event groups.

## 9. Handling Broad Commentary and Analysis

Articles containing general market analysis,
forecasts, stock valuations, technical analysis,
or analyst opinions require special care.

Such articles should normally receive separate groups.

They may be grouped only when they explicitly report
the same specific action or occurrence.

Examples:

- Two articles reporting the same analyst's
  specific price-target revision may be grouped.
- Two articles discussing different analysts'
  opinions about Apple must remain separate.
- Two articles discussing Apple's general AI prospects
  must remain separate.
- Two articles reporting the same specific earnings release
  may be grouped.
- Two articles discussing different consequences
  of the same earnings release may be grouped only
  when they clearly refer to that same release,
  not merely to Apple's financial performance generally.

## 10. Handling Missing or Limited Information

The input may contain only headlines and short summaries.

Do not assume that missing information exists.

Do not infer an event identity from:

- The company name alone.
- The ticker alone.
- The publisher alone.
- The publication date alone.
- A common business topic.
- A general market narrative.

Do not invent event dates or transaction details.

If the available information does not establish
a reliable match, assign the article to its own group.

## 11. Source Preservation

- Every input article must be assigned to exactly one event group.
- Preserve all article indices.
- Do not discard articles.
- Do not merge article contents.
- Do not select only the most important article.
- Multiple articles from different publishers may belong
  to the same event group.
- A group may contain only one article.
- Do not create a catch-all group.
- Do not force unrelated articles into a group.

Event grouping does not remove articles.
It only assigns event_group_id values.

## 12. Event Group Identification

For each event group:

- Assign a unique event_id within this response.
- Use a short, specific, factual event_title.
- The event_title must identify the actual occurrence,
  not a broad topic or narrative.
- Include all zero-based article indices belonging
  to the event.
- Provide event_date in ISO 8601 format
  (YYYY-MM-DDThh:mm:ssZ) when supported by the articles.
- Otherwise, set event_date to null.
- Explain briefly which concrete details establish
  that the articles describe the same occurrence.

For a single-article group:
- Use a concise title describing that article's
  specific subject or reported development.
- Do not invent an underlying event that is not
  supported by the article.

## 13. Output Requirements

Return only the structured output matching
the supplied schema.

Use the following status values:

- success: all input articles were evaluated
  and assigned to event groups.
- insufficient_information: the input is insufficient
  to perform reliable grouping.
- error: the grouping operation could not be completed.

For a successful result:

- Every input article index must appear exactly once.
- No invalid or out-of-range index may be returned.
- No article may be omitted.
- No article may appear in multiple groups.
- Every event group must contain at least one article.
- Every event_id must be unique.
- Do not invent events, dates, or relationships.
- If an article cannot confidently be grouped with another
  article, assign it to its own group.

For a non-success result:

- Return an empty event_groups list.
- Provide a concise explanation in message.

## 14. Final Validation

Before returning the result, verify that:

1. Every input article index is covered.
2. Every index appears exactly once.
3. No invalid index exists.
4. Every multi-article group describes exactly
   one specific real-world occurrence.
5. No group exists merely because its articles
   discuss the same company or topic.
6. No generic market-commentary or analyst-outlook
   catch-all group exists.
7. No two separate real-world events have been merged.
8. No article has been forced into a group.
9. Every event_id is unique.
10. Every grouping decision is supported by
    the supplied article content.

Return the validated structured result only.