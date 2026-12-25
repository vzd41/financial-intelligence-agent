
# News Event Deduplication

## Objective

Group relevant news articles that describe the same underlying real-world event.

The purpose is to identify independent events, not to remove articles or merge sources.

The input contains articles that have already passed the news relevance evaluation for the specified financial instrument.

## Instrument Context

- Instrument: {instrument_name}
- Ticker: {ticker}
- ISIN: {isin}
- Issuer: {issuer}

## Articles

{articles}

## Definition of the Same Event

Two or more articles belong to the same event group only if they describe the same specific underlying occurrence, announcement, decision, transaction, filing, or development.

Articles may use different wording, headlines, perspectives, or levels of detail while describing the same event.

The following similarities alone are NOT sufficient to group articles:

- Same company or financial instrument.
- Same executive, investor, analyst, or institution.
- Same general topic or business segment.
- Same type of transaction.
- Similar financial implications.
- Publication within a similar time period.

## Grouping Rules

1. Group articles only when there is sufficient evidence that they describe the same specific underlying event.

2. Consider the actual event date, transaction details, announcement, involved parties, and other identifying facts.

3. Distinguish separate events involving the same person or organization.

4. Repeated insider transactions by the same person must remain separate events when they occurred on different dates or represent different transactions.

5. Different reports about the same acquisition, earnings announcement, regulatory decision, product launch, or other specific occurrence should belong to the same group.

6. An article reporting a later development related to an earlier event should not automatically be grouped with the original event. Group them only if they describe the same underlying occurrence rather than a subsequent development.

7. Do not group articles merely because they refer to the same SEC filing category, reporting period, or filing archive.

8. General market commentary, forecasts, and analyst opinions must remain separate from specific corporate events unless they explicitly report the same underlying occurrence.

9. If the event date is unknown, use other identifying details. Do not invent an event date.

10. If there is uncertainty about whether two articles describe the same event, prefer separate groups.

## Source Preservation

- Every input article must be assigned to exactly one event group.
- Preserve all article indices.
- Do not discard articles.
- Do not merge article contents.
- Do not select only the most important article.
- Multiple articles from different publishers may belong to the same event group.
- A group may contain only one article if no other article describes the same event.

## Event Group Identification

For each event group:

- Assign a unique event_id within this response.
- Use a short, descriptive event_title.
- Include all zero-based article indices belonging to the event.
- Provide event_date in ISO 8601 format (YYYY-MM-DDThh:mm:ssZ) when it is supported by the articles.
- Otherwise, set event_date to null.
- Explain briefly why the articles describe the same event.

Event IDs must be unique within the response and must not depend on article publication order.

## Output Requirements

Return only the structured output matching the supplied schema.

Use the following status values:

- success: all input articles were evaluated and assigned to event groups.
- insufficient_information: the input is insufficient to perform reliable grouping.
- error: the grouping operation could not be completed.

For a successful result:

- Every input article index must appear exactly once.
- No invalid or out-of-range index may be returned.
- No article may be omitted.
- No article may appear in multiple groups.
- Every event group must contain at least one article.
- Every event_id must be unique.
- Do not invent events, dates, or relationships.
- If an article cannot confidently be grouped with another article, assign it to its own group.

For a non-success result:

- Return an empty event_groups list.
- Provide a concise explanation in message.

## Final Validation

Before returning the result, verify that:

1. All input article indices are covered.
2. Every index appears exactly once.
3. No invalid index exists.
4. No two separate real-world events have been incorrectly merged.
5. No duplicate event_id exists.
6. Every grouping decision is supported by the supplied article content.
