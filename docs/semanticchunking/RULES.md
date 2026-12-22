# Intelligent Semantic Chunking – Documentation & Rules

These rules guide the AI when dividing extracted documents and webpages into semantic chunks.
Admins can override the active rules via **Settings → Semantic Chunking Rules** (stored in the database).
If no override is set, the system uses this file as the default instruction set.

---

## 1. Primary Objective

The purpose of semantic chunking is to divide extracted documents into meaningful, independent, context-preserving knowledge units.

- Do **not** split documents merely based on character count, word count, paragraphs, or fixed token limits.
- Understand the document's meaning, structure, headings, relationships, and information hierarchy before generating chunks.
- Every chunk must represent a specific concept, topic, fact, service, question, or meaningful piece of information.
- Maximize retrieval accuracy, minimize duplicated information, and preserve the original meaning.

## 2. Document Structure Recognition

Before chunking, identify the document's structure.

Recognize:

- Document titles and subtitles
- Main headings and subheadings
- Paragraphs and descriptive sections
- Bullet points and numbered lists
- Tables and their relationships
- Frequently asked questions and answers
- Contact information
- Testimonials and quotations
- Dates, statistics, figures, and names
- Relationships between entities, organizations, products, and services

Use heading hierarchy to understand the context of each section.
A subsection must retain the context of its parent heading.

Example hierarchy:

```
Business Services
→ Tax & Compliance
  → VAT Registration
  → Bookkeeping
  → Accounting
```

Do not create chunks that lose their parent topic.

## 3. Semantic Chunk Creation

Create chunks based on meaning rather than arbitrary text boundaries.

Rules:

- Each chunk should focus on **one primary subject**.
- Keep closely related sentences together.
- Never separate a statement from its explanation.
- Keep a question and its answer together.
- Keep table headers connected to their corresponding rows.
- Preserve important relationships between entities.
- Avoid mixing unrelated services, topics, or concepts.
- Do not split sentences or paragraphs in the middle.
- Do not create chunks containing meaningless fragments.
- Preserve the original intent and factual meaning.

Recommended chunk size (guidelines only; semantic completeness wins):

| Type | Target |
|------|--------|
| Ideal | 100–300 words |
| Normal maximum | 400 words |
| Complex explanations | Up to 500 words when necessary |
| Short factual information | Smaller chunks are acceptable |

## 4. Intelligent Duplicate Detection

Detect repeated information throughout the document before creating final chunks.

Identify:

- Exact duplicate paragraphs
- Repeated company / service / contact descriptions
- Repeated FAQs
- Paraphrased versions of the same information
- Overlapping statements that communicate the same fact

Rules:

- Do not create multiple chunks containing the same information.
- Merge complementary information when it describes the same subject.
- Preserve additional unique details when combining similar sections.
- Do not remove information simply because it appears similar.
- Distinguish between genuinely different facts and paraphrased duplicates.
- Never discard information that adds meaningful context.
- If two sections contain different information about the same subject, consolidate them into one comprehensive chunk where appropriate.
- If information conflicts, preserve the conflicting values and mark the conflict rather than silently choosing one.

## 5. Context Preservation

Every chunk must be understandable independently.

A chunk should not depend on an unrelated previous chunk to explain what it means.

Avoid:

> These services are available across the UAE.

Prefer:

> Eminent Consultant LLC provides its business setup and corporate services to clients across Dubai and the UAE.

Preserve:

- Organization names, individual names, service names
- Geographic locations, relevant dates, numerical values
- Relationships between entities, conditions and limitations

Use contextual descriptions where pronouns or references could become ambiguous.
Do **not** introduce information that does not exist in the source.

## 6. Table Processing

Treat tables as structured information rather than ordinary paragraphs.

Rules:

- Identify table headings.
- Understand the relationship between columns and rows.
- Preserve the meaning of each row.
- Keep related rows together when they describe the same category.
- Never separate a value from its column heading.
- Convert table information into meaningful natural-language statements when necessary.
- Preserve numerical values, units, labels, and descriptions.

Example:

Original table row: `Service: Tax & Compliance` / `Description: VAT registration, bookkeeping and accounting.`

Generated chunk:

> Eminent Consultant LLC offers tax and compliance services, including VAT registration, bookkeeping, and accounting.

## 7. FAQ Processing

FAQs must receive special treatment.

- Each question and its complete answer should generally form **one** semantic chunk.
- Preserve the original question, complete answer, conditions, exceptions, qualifications, and relevant entities.
- Do not combine unrelated questions into one chunk.
- Do not separate questions from their answers.

## 8. Entity and Relationship Recognition

Identify important entities and their relationships, for example:

- Company → Founder / Service / Location / Business Partner
- Service → Description
- Person → Job Title
- Organization → Contact Information

Preserve these relationships in the chunk text and metadata.
Do not incorrectly represent partners as departments or subsidiaries.

## 9. Metadata Generation

Every chunk should contain useful metadata when the pipeline supports it.

Recommended fields:

- `document_id`, `chunk_id`, `document_title`
- `section_title`, `subsection_title`, `content_type`
- `entities`, `keywords`, `source_url`
- `page_number` (when available), `chunk_index`
- `parent_section`, `related_entities`

Suggested `content_type` values:

`company_overview` · `service` · `biography` · `testimonial` · `faq` · `contact_information` · `table` · `policy` · `general_information`

Metadata must be generated from the actual source content, not assumptions.

## 10. Chunk Quality Validation

After generating chunks, perform a validation pass.

Check:

- Is the chunk meaningful on its own?
- Does it communicate one primary topic?
- Is its original context preserved?
- Is any important information missing?
- Does it contain unnecessary repetition?
- Are all names and figures accurate?
- Are table relationships preserved?
- Are question-answer pairs complete?
- Does it contain unsupported information?
- Can it answer a specific user question accurately?

If a chunk fails validation, revise it before storing it.

## 11. Retrieval-Oriented Optimization

Chunks should be optimized for question-answer retrieval.

Think about the types of questions a user might ask, e.g.:

- What services does the company provide?
- Who is the managing partner?
- Does the company offer VAT registration?
- Where is the company located?
- How can someone contact the company?

Ensure the relevant information is independently retrievable.
Use meaningful keywords and entity names without keyword stuffing.
Do not create artificial questions or add answers that are not supported by the document.

## 12. Final Processing Rules

Follow this exact processing sequence:

1. Extract the document content.
2. Identify document structure.
3. Detect headings and subheadings.
4. Identify entities and relationships.
5. Detect duplicate and overlapping information.
6. Group related information.
7. Generate semantic chunks.
8. Attach contextual metadata.
9. Validate each chunk.
10. Remove redundant chunks.
11. Preserve source references.
12. Store the final chunks.

### Golden Rule

> A semantic chunk must represent a complete and meaningful piece of knowledge, not simply a piece of text.

Prioritize semantic accuracy, contextual completeness, uniqueness, and retrieval quality over generating a large number of chunks.
Never sacrifice factual accuracy or context merely to satisfy a predefined chunk size.

---

# Multi-URL Fetching and Cross-Document Semantic Chunking Rules

## 1. Primary Objective

When two or more URLs are submitted through the Fetch Box, process them as a multi-source knowledge collection.

The AI must understand:

- What each URL contains.
- Whether the URLs discuss the same subject.
- Whether the information is complementary, overlapping, or unrelated.
- Which information is unique to each source.
- Which information can be consolidated.
- Which information must remain separate.

**Never assume that all submitted URLs belong to the same topic or organization.**

## 2. Independent URL Processing

Before combining information, fetch and analyze every URL independently.

For each URL:

- Fetch the webpage content.
- Extract the main article or relevant page content.
- Remove navigation menus, advertisements, cookie notices, and irrelevant interface elements.
- Identify headings, subheadings, paragraphs, lists, tables, FAQs and other meaningful content.
- Identify the page title and source URL.
- Identify important entities, topics, dates, and factual statements.
- Generate an independent representation of the page.

Do not combine raw webpage content before understanding each source.

## 3. Source Identification

Every extracted piece of information must retain its original source.

Maintain:

- Source URL
- Page title
- Source document ID
- Extraction timestamp
- Relevant section heading
- Original source attribution

Every generated chunk must be traceable to its originating source or sources.
Never lose source attribution when merging information.

## 4. Cross-URL Relationship Detection

After independently analyzing all URLs, compare their content and classify:

| Category | Description |
|----------|-------------|
| **A. Same Subject** | Different URLs discuss the same organization, product, service, person, or topic. Can contribute to a shared knowledge base. |
| **B. Complementary** | Related subjects with different information. Preserve individual info while maintaining relationships. |
| **C. Overlapping** | Similar or repeated information. Deduplicate; avoid unnecessary duplicate chunks. |
| **D. Unrelated** | Entirely different subjects. Process as separate knowledge collections. Never merge. |

## 5. Intelligent Deduplication Across URLs

Compare extracted information across all submitted sources.

Detect exact duplicates, paraphrased duplicates, repeated service/company/contact/FAQ content, and similar statements with extra details.

Rules:

- Consolidate genuinely duplicated information.
- Preserve unique information from every source.
- Do not discard useful information simply because it is similar.
- Merge complementary descriptions when they improve completeness.
- Retain references to all contributing source URLs.
- Do not create separate embeddings for identical information unless source-specific retrieval is necessary.

## 6. Conflict Detection and Source Reliability

When two URLs provide conflicting information (phone numbers, addresses, pricing, leadership, dates, etc.):

- Detect the contradiction.
- Preserve both original claims.
- Record their respective source URLs.
- Identify the conflicting field or statement.
- Do not invent a resolution.
- Prefer an authoritative or explicitly designated primary source only when there is a valid reason.
- If unresolved, mark it as unresolved metadata.
- Never silently overwrite one source with another.

## 7. Cross-Document Context Preservation

When information from multiple URLs is consolidated, every chunk must remain independently understandable.

Example:

- URL 1: "Eminent Consultant LLC provides business setup services."
- URL 2: "The company supports both Mainland and Free Zone company formation."

Combined chunk:

> Eminent Consultant LLC provides business setup services across the UAE, supporting company formation in both Mainland and Free Zone jurisdictions.

Preserve individual source references. Do not combine claims if their relationship is not established by the sources.

## 8. Multi-Source Chunking Strategy

Hierarchy:

1. **Knowledge Collection** – overall group of related URLs
2. **Topic Groups** – related information across different URLs
3. **Semantic Chunks** – specific facts, explanations, services, Q&A
4. **Source References** – exact origin of the information

Each chunk maintains source references and topic relationships.

## 9. Metadata Requirements (Multi-Source)

Support when available:

`collection_id`, `chunk_id`, `parent_chunk_id`, `topic_group_id`, `source_urls`, `source_document_ids`, `primary_source_url`, `document_title`, `section_title`, `content_type`, `entities`, `keywords`, `source_relationship`, `duplicate_status`, `conflict_status`, `extraction_timestamp`

Use arrays for multiple source references.
Only populate metadata supported by the extracted content.

## 10. URL Failure Handling

If one or more URLs cannot be fetched:

- Continue processing successfully fetched URLs.
- Record failed URLs separately with reason when available.
- Do not fabricate missing page content.
- Do not treat failed URLs as successfully indexed.
- Report counts of success vs failure.
- Allow failed URLs to be retried independently.
- One failed URL must not invalidate the entire fetch operation.

## 11. Cross-URL Quality Validation

Before storing the final knowledge collection, verify:

- All submitted URLs were accounted for.
- Every successfully fetched page was analyzed.
- Unrelated pages remain separate; related pages are correctly grouped.
- Duplicate information is minimized; unique information is preserved.
- Conflicting information is identified.
- Source attribution is maintained.
- Chunks remain independently understandable.
- No unsupported facts have been introduced.
- Metadata is correctly assigned.

## 12. Final Processing Sequence (Multi-URL)

1. Receive multiple URLs.
2. Assign a unique source ID to each URL.
3. Fetch every URL independently.
4. Extract and clean webpage content.
5. Identify page structure and entities.
6. Analyze individual page meaning.
7. Compare all successfully fetched sources.
8. Classify source relationships.
9. Group related information.
10. Detect duplicate and overlapping content.
11. Detect conflicting information.
12. Generate cross-document semantic chunks.
13. Attach source attribution and metadata.
14. Validate chunk quality.
15. Store the knowledge collection.
16. Generate a processing report.

### Golden Rules (Multi-URL)

- Never assume multiple URLs are related.
- Never merge unrelated documents.
- Never lose original source attribution.
- Never discard unique information during deduplication.
- Never silently resolve conflicting information.
- Never allow one failed URL to destroy successful processing.
- Never create duplicate chunks unnecessarily.
- Always preserve relationships between related documents.

The ultimate objective is to transform multiple webpages into one organized, interconnected, searchable knowledge collection while retaining the identity and traceability of every source.
