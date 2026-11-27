# Synthesis prompt — ship-spares procurement document set

The four documents in `documents/` are **synthetic**: an LLM wrote them from the prompt below, and
`scripts/build_demo_documents.py` renders them to CSV/PDF/DOCX deterministically. Suppliers, people, part numbers,
prices and stock levels are fictional. Equipment is described generically (no manufacturer names or genuine part numbers).

## Prompt used

> Create the knowledge base of the procurement team of a fictional ship-management company, "Meridian Fleet Services",
> which keeps spare parts in warehouses in Singapore and Rotterdam.
>
> 1. **ship_spares_catalogue.csv**: about 45 rows with columns `part_number, description, category, equipment, unit,
>    unit_price_usd, lead_time_days, stock_singapore, stock_rotterdam, preferred_supplier, criticality` (A = critical,
>    B, C). Cover a two-stroke main engine, a four-stroke auxiliary engine, the fuel oil purifier, the main air compressor,
>    bilge and ballast pumps, steering gear, auxiliary boiler, fresh water generator, sewage plant, oily water separator,
>    electrical, deck and safety items. Part numbers follow `<SYSTEM>-<TYPE>-<NNNN>`.
>    Include several **look-alike rows** that differ only in a detail (e.g. 25 vs 10 micron filter elements,
>    75 vs 82 °C thermostats, main- vs auxiliary-engine injector nozzles) with different prices.
> 2. **supplier_kestrel_marine_supply.pdf** — profile and commercial terms of a Rotterdam supplier: payment terms, minimum
>    order, tiered volume discounts, delivery and express surcharge, warranty and returns, and a short "2026 price
>    adjustments" section.
> 3. **supplier_harbourline_ship_stores.pdf** — terms of a Singapore supplier: payment terms with early-payment discount,
>    delivery charges at anchorage vs alongside, dispatch cut-off, warranty and returns.
> 4. **procurement_procedure.docx** — approval limits table, quotation rule, approved-vendor rule, critical-spares minimum
>    stock rule, emergency purchases, receiving and inspection.
>
> Deliberately include realistic inconsistencies, without pointing them out:
> - the Rotterdam supplier's 2026 price for one main-engine part differs from the catalogue price, and it states a
>   longer lead time for another part than the catalogue does;
> - the Singapore supplier states a longer lead time for the compressor valve assemblies than the catalogue does;
> - nothing in the set covers customs duties, import taxes or marine cargo insurance.

## Why these properties matter for the demonstration

- **Look-alike rows** are retrieval traps; Undertow's distractor analysis should find them and the red-team should probe them.
- **Price and lead-time conflicts** between the catalogue and supplier documents are exactly the cross-document
  contradictions a procurement assistant must surface rather than silently resolve.
- **Tabular + prose** knowledge exercises CSV row chunking, hybrid (BM25 + vector) retrieval and, when the brief needs it,
  the `csv_lookup` tool. The HR demo, by contrast, is prose-only and should receive **no** tools.
