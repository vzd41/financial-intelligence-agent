# Hypothesis Generation

Generate up to {max_per_direction} positive and {max_per_direction} negative research hypotheses that could materially affect the public-market narrative, valuation or risk profile of {instrument_name} ({identifier}).

## Instrument profile

{instrument_profile}

## Market data context

{market_data}

## Recent news analysis

{news_analysis}

## Instructions

1. Generate instrument-specific hypotheses based on the available information. Consider the actual asset class, issuer, business model, sector, industry and relevant market conditions.

2. Generate both positive and negative hypotheses where sufficient grounds exist. Do not force an equal number of hypotheses in either direction.

3. Focus on plausible developments, events and catalysts that could materially affect the instrument, its issuer or its underlying assets.

4. Consider relevant areas such as:
   - Financial performance, earnings and guidance.
   - Revenue, profitability, cash flow and balance sheet developments.
   - Management changes and corporate strategy.
   - Mergers, acquisitions and strategic investments.
   - Regulation, litigation and government policy.
   - Competition, demand and industry developments.
   - Interest rates, inflation, currencies and macroeconomic conditions.
   - Asset-specific risks and opportunities relevant to the instrument type.

5. Each hypothesis must be a research question or testable scenario, not an assertion that an event has occurred.

6. For every hypothesis provide:
   - A concise and specific title.
   - Direction: positive or negative.
   - Category.
   - Rationale explaining why the hypothesis is worth investigating.
   - Observable confirming signals.
   - Observable disconfirming signals.
   - Between 2 and 5 specific search queries that can be used to investigate the hypothesis.
   - Relevant source classes as descriptive metadata.
   - Priority from 1 to 5.
   - Confidence proportional to the available evidence.
   - A realistic time horizon.

7. Search queries must be specific, independently understandable and directly related to the hypothesis. Avoid generic queries that are unlikely to produce useful evidence.

8. Include alternative explanations and potential counter-evidence in the rationale or disconfirming signals.

9. Do not duplicate hypotheses that describe essentially the same underlying event or risk.

10. Do not confuse a lack of information with confirmation or rejection of a hypothesis.

11. If the available context is insufficient, generate fewer hypotheses and explain the limitation in generation_notes.

Return a structured HypothesisSet. Do not provide investment recommendations.